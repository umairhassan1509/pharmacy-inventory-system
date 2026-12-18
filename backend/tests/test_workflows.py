from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4
import pytest
from app import create_app
from app.demo_inventory import seed_demo_inventory
from app.extensions import db, password_hasher
from app.models import Batch, Medicine, Movement, Sale, Settings, User


@pytest.fixture
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "SQLALCHEMY_DATABASE_URI": f'sqlite:///{tmp_path / "test.db"}',
            "RATELIMIT_ENABLED": False,
        }
    )
    with application.app_context():
        db.create_all()
        db.session.add(Settings(id=1))
        for role in ("admin", "inventory", "pharmacist", "manager"):
            db.session.add(
                User(
                    name=role,
                    email=f"{role}@test.local",
                    role=role,
                    password_hash=password_hasher.hash("Test password 123!"),
                )
            )
        db.session.commit()
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, role="admin"):
    csrf = client.get("/api/auth/session").json["csrf_token"]
    result = client.post(
        "/api/auth/login",
        json={"email": f"{role}@test.local", "password": "Test password 123!"},
        headers={"X-CSRFToken": csrf},
    )
    assert result.status_code == 200
    return {"X-CSRFToken": result.json["csrf_token"]}


def medicine(client, headers):
    result = client.post(
        "/api/medicines",
        headers=headers,
        json={
            "name": "Paracetamol",
            "category": "Analgesic",
            "strength": "500 mg",
            "minimum_stock": 10,
        },
    )
    assert result.status_code == 201
    return result.json["id"]


def receipt(client, headers, med, offset=30, number="A", quantity=20, key=None):
    return client.post(
        "/api/receipts",
        headers=headers,
        json={
            "medicine_id": med,
            "number": number,
            "quantity": quantity,
            "tax_category": "STANDARD-RATED",
            "purchase_date": (date.today() - timedelta(days=100)).isoformat(),
            "expiry_date": (date.today() + timedelta(days=offset)).isoformat(),
            "request_key": key or str(uuid4()),
        },
    )


def expired_batch(app, client, headers, medicine_id, **batch_details):
    result = receipt(client, headers, medicine_id, **batch_details)
    assert result.status_code == 201
    batch_id = result.json["id"]
    with app.app_context():
        db.session.get(Batch, batch_id).expiry_date = date.today() - timedelta(days=1)
        db.session.commit()
    return batch_id


def test_receiving_batch_dates_and_invoice_category(client):
    headers = login(client)
    medicine_id = medicine(client, headers)
    today = date.today()
    data = {
        "medicine_id": medicine_id,
        "number": "RECEIVING-1",
        "quantity": 10,
        "tax_category": "STANDARD-RATED",
        "purchase_date": today.isoformat(),
        "expiry_date": (today + timedelta(days=30)).isoformat(),
        "request_key": str(uuid4()),
    }

    missing = {key: value for key, value in data.items() if key != "tax_category"}
    assert client.post("/api/receipts", json=missing, headers=headers).status_code == 400
    assert client.post("/api/receipts", json={**data, "tax_category": "DEFAULT"}, headers=headers).status_code == 400
    assert client.post("/api/receipts", json=data, headers=headers).status_code == 201
    manufactured = (today - timedelta(days=30)).isoformat()
    second = dict(data, manufacturing_date=manufactured, tax_category="EXEMPT", request_key=str(uuid4()))
    assert client.post("/api/receipts", json=second, headers=headers).status_code == 201
    assert client.post("/api/receipts", json=second, headers=headers).json["replayed"]
    assert client.post("/api/receipts", json=data, headers=headers).json["replayed"]

    for change, expected in [
        ({"tax_category": "0.0%"}, 400),
        ({"tax_category": "ZERO-RATED"}, 409),
        ({"manufacturing_date": (today + timedelta(days=1)).isoformat()}, 400),
        ({"manufacturing_date": today.isoformat(), "request_key": str(uuid4())}, 409),
    ]:
        response = client.post("/api/receipts", json={**second, **change}, headers=headers)
        assert response.status_code == expected

    batch = client.get("/api/batches").json["batches"][0]
    assert batch["manufacturing_date"] == manufactured
    assert batch["quantity"] == 20
    history = client.get("/api/movements").json["movements"]
    assert [row["tax_category"] for row in history] == ["EXEMPT", "STANDARD-RATED"]


@pytest.mark.parametrize("category", ["STANDARD-RATED", "REDUCED-RATED", "ZERO-RATED", "EXEMPT"])
def test_receive_accepts_explicit_tax_categories(client, category):
    headers = login(client)
    med = medicine(client, headers)
    today = date.today()
    data = dict(medicine_id=med, number="CATEGORY", quantity=1,
                purchase_date=today.isoformat(), expiry_date=(today + timedelta(days=30)).isoformat(),
                tax_category=category, request_key=str(uuid4()))
    assert client.post("/api/receipts", json=data, headers=headers).status_code == 201
    assert client.get("/api/movements").json["movements"][0]["tax_category"] == category


def test_csrf_login_hash_and_logout(app, client):
    assert client.get("/api/medicines").status_code == 401
    assert client.post("/api/auth/login", json={}).status_code == 400
    headers = login(client)
    with app.app_context():
        assert db.session.get(User, 1).password_hash.startswith("$argon2id$")
    logout = client.post("/api/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert client.get("/api/medicines").status_code == 401
    staff_credentials = {
        "email": "inventory@test.local",
        "password": "Test password 123!",
    }
    assert client.post("/api/auth/login", json=staff_credentials, headers=headers).status_code == 400
    staff_login = client.post(
        "/api/auth/login",
        json=staff_credentials,
        headers={"X-CSRFToken": logout.json["csrf_token"]},
    )
    assert staff_login.status_code == 200
    assert staff_login.json["user"]["role"] == "inventory"
    assert client.get("/api/medicines").status_code == 200
    assert client.get("/api/users").status_code == 403


def test_only_main_admin_and_default_expiry_window(client):
    headers = login(client)
    assert client.get("/api/settings").json["near_expiry_days"] == 7
    response = client.post("/api/users", headers=headers, json={
        "name": "Second admin", "email": "second@example.test", "role": "admin",
        "password": "Temporary test password!",
    })
    assert response.status_code == 403
    med = medicine(client, headers)
    for offset in (7, 8):
        receipt(client, headers, med, offset=offset, number=str(offset))
    assert client.get("/api/dashboard").json["near_expiry_count"] == 1


@pytest.mark.parametrize(
    "role,path,method",
    [
        ("manager", "/api/medicines", "post"),
        ("pharmacist", "/api/receipts", "post"),
        ("inventory", "/api/sales", "post"),
        ("inventory", "/api/reports", "get"),
        ("manager", "/api/users", "get"),
    ],
)
def test_role_boundaries(client, role, path, method):
    headers = login(client, role)
    assert getattr(client, method)(path, headers=headers, json={}).status_code == 403


def test_receive_fefo_sale_and_reports(app, client):
    h = login(client)
    med = medicine(client, h)
    expired = expired_batch(app, client, h, med, number="EX")
    early = receipt(client, h, med, offset=0, number="EARLY").json["id"]
    receipt(client, h, med, offset=180, number="LATER")
    assert client.get(f"/api/fefo/{med}").json["batch"]["id"] == early
    assert (
        client.post(
            "/api/sales",
            headers=h,
            json={"batch_id": expired, "quantity": 1, "request_key": str(uuid4())},
        ).status_code
        == 409
    )
    key = str(uuid4())
    payload = {"batch_id": early, "quantity": 15, "request_key": key}
    assert client.post("/api/sales", headers=h, json=payload).status_code == 201
    assert client.post("/api/sales", headers=h, json=payload).json["replayed"]
    assert (
        client.post(
            "/api/sales", headers=h, json={**payload, "quantity": 1}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/sales",
            headers=h,
            json={**payload, "quantity": 6, "request_key": str(uuid4())},
        ).status_code
        == 409
    )
    stock = client.get("/api/medicines").json["medicines"][0]
    assert stock["usable_stock"] == 25  # Excludes the 20 expired units.
    with app.app_context():
        assert db.session.query(Sale).count() == 1
        assert db.session.query(Movement).count() == 4
        assert db.session.get(Batch, early).quantity == 5
    assert client.get("/api/reports?kind=sales").json["rows"][0]["quantity"] == 15
    assert client.get("/api/reports?kind=stock&format=csv").mimetype == "text/csv"


def test_receiving_only_adds_usable_stock(client):
    headers = login(client, "inventory")
    product = medicine(client, headers)
    expired = receipt(client, headers, product, offset=-1, quantity=30)
    assert expired.status_code == 400
    assert "This batch has expired" in expired.json["error"]
    assert client.get("/api/dashboard?summary=1").json["usable_units"] == 0
    assert client.get("/api/batches").json["batches"] == []
    assert client.get("/api/movements").json["movements"] == []

    key = str(uuid4())
    assert receipt(client, headers, product, offset=0, quantity=30, key=key).status_code == 201
    assert receipt(client, headers, product, offset=0, quantity=30, key=key).json["replayed"]
    assert client.get("/api/dashboard?summary=1").json["usable_units"] == 30


@pytest.mark.parametrize("expired", [False, True])
def test_adjustments_can_only_deduct_existing_stock(app, client, expired):
    headers = login(client, "inventory")
    med = medicine(client, headers)
    batch = (
        expired_batch(app, client, headers, med, quantity=20)
        if expired else receipt(client, headers, med, quantity=20).json["id"]
    )

    def adjust(quantity, reason="Damaged", key=None):
        return client.post("/api/adjustments", headers=headers, json={
            "batch_id": batch, "quantity": quantity, "reason": reason,
            "request_key": key or str(uuid4()),
        })

    def assert_stock(quantity, adjustments):
        with app.app_context():
            assert db.session.get(Batch, batch).quantity == quantity
            events = db.session.scalars(db.select(Movement).where(
                Movement.batch_id == batch, Movement.kind == "adjusted",
            ).order_by(Movement.id)).all()
            assert [event.quantity for event in events] == adjustments
            assert all(event.reason == "Damaged" for event in events)

    for invalid, status in [(1, 400), (500, 400), (100000000, 400),
                            (0, 400), (-21, 409), (-1.5, 400)]:
        assert adjust(invalid).status_code == status
        assert_stock(20, [])
    assert adjust(-1, reason="").status_code == 400
    assert_stock(20, [])
    key = str(uuid4())
    assert adjust(-5, key=key).status_code == 201
    assert adjust(-5, key=key).json["replayed"]
    assert_stock(15, [-5])
    assert adjust(-16).status_code == 409
    assert adjust(-15).status_code == 201
    assert_stock(0, [-5, -15])
    assert adjust(-1).status_code == 409
    assert adjust(1).status_code == 400
    assert_stock(0, [-5, -15])
    if not expired:
        assert receipt(client, headers, med, quantity=4).status_code == 201
        assert_stock(4, [-5, -15])


def test_receipt_identity_retries_and_adjustment(client):
    h = login(client)
    med = medicine(client, h)
    key = str(uuid4())
    first = receipt(client, h, med, key=key)
    assert first.status_code == 201
    assert receipt(client, h, med, key=key).json["replayed"]
    assert receipt(client, h, med, key=key, quantity=5).status_code == 409
    assert receipt(client, h, med, offset=31).status_code == 409
    assert receipt(client, h, med, quantity=5).status_code == 201
    batch = first.json["id"]
    body = {
        "batch_id": batch,
        "quantity": -26,
        "reason": "Damaged",
        "request_key": str(uuid4()),
    }
    assert client.post("/api/adjustments", headers=h, json=body).status_code == 409
    body.update(quantity=-20, request_key=str(uuid4()))
    assert client.post("/api/adjustments", headers=h, json=body).status_code == 201
    assert client.post("/api/adjustments", headers=h, json=body).json["replayed"]
    med = client.get("/api/medicines").json["medicines"][0]
    assert (
        med["low_stock"] and med["usable_stock"] == 5 and med["reorder_quantity"] == 15
    )


def test_account_deactivation_invalidates_existing_session(app, client):
    admin_headers = login(client)
    staff = app.test_client()
    login(staff, "inventory")
    response = client.put(
        "/api/users/2",
        headers=admin_headers,
        json={
            "name": "Stock staff",
            "email": "inventory@test.local",
            "role": "inventory",
            "active": False,
        },
    )
    assert response.status_code == 200
    assert staff.get("/api/medicines").status_code == 401
    assert (
        client.put(
            "/api/users/1",
            headers=admin_headers,
            json={
                "name": "Admin",
                "email": "admin@test.local",
                "role": "manager",
                "active": True,
            },
        ).status_code
        == 400
    )


def test_validation_and_filters(app, client):
    h = login(client)
    med = medicine(client, h)
    assert receipt(client, h, med, quantity=-5).status_code == 400
    assert receipt(client, h, med, quantity=True).status_code == 400
    expired_batch(app, client, h, med, number="X")
    receipt(client, h, med, offset=30, number="N")
    assert (
        len(client.get("/api/batches?status=expired&stock=available").json["batches"])
        == 1
    )
    assert client.get("/api/reports?kind=sales&from=wrong").status_code == 400
    assert client.get("/api/medicines?q=missing").json["medicines"] == []


def test_concurrent_sales_cannot_oversell(app, client):
    from concurrent.futures import ThreadPoolExecutor

    h = login(client)
    med = medicine(client, h)
    batch = receipt(client, h, med, quantity=10).json["id"]
    clients = [app.test_client(), app.test_client()]
    headers = [login(c, "pharmacist") for c in clients]

    def sell(i):
        return (
            clients[i]
            .post(
                "/api/sales",
                headers=headers[i],
                json={"batch_id": batch, "quantity": 7, "request_key": str(uuid4())},
            )
            .status_code
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(sell, range(2)))
    assert sorted(statuses) == [201, 409]
    with app.app_context():
        assert db.session.get(Batch, batch).quantity == 3
        assert db.session.query(Sale).count() == 1


def lookup_product(client, headers, name, **changes):
    values = {
        "name": name,
        "category": "Test category",
        "strength": "10 mg",
        "minimum_stock": 5,
        "generic_name": "Test ingredient",
        "dosage_form": "Tablet",
        "route": "Oral",
        "release_type": "Immediate",
        "conditions": ["Test condition"],
        **changes,
    }
    result = client.post("/api/medicines", headers=headers, json=values)
    assert result.status_code == 201
    return result.json["id"]


def test_medicine_lookup_matches_only_recorded_formulation_in_usable_stock(app, client):
    headers = login(client)
    requested = lookup_product(client, headers, "Requested brand")
    available = lookup_product(client, headers, "Available generic", route="oral")
    expired = lookup_product(client, headers, "Expired generic")
    expired_batch(app, client, headers, expired)
    receipt(client, headers, available)
    for name, fields in (
        ("Other dose", {"strength": "20 mg"}),
        ("Other ingredient", {"generic_name": "Test ingredient and another ingredient"}),
        ("Other form", {"dosage_form": "Capsule"}),
        ("Other route", {"route": "Sublingual"}),
        ("Other release", {"release_type": "Extended"}),
        ("Incomplete entry", {"release_type": ""}),
    ):
        candidate = lookup_product(client, headers, name, **fields)
        receipt(client, headers, candidate)

    def search(query):
        response = client.get("/api/medicines/lookup", query_string={"mode": "medicine", "q": query})
        assert response.status_code == 200
        return response.json["medicines"]

    partial, = search("Request")
    assert partial["id"] == requested and partial["alternatives"] == []
    result, = search("  REQUESTED Brand   10 MG ")
    assert result["id"] == requested
    assert result["generic_name"] == "Test ingredient"
    assert [match["id"] for match in result["alternatives"]] == [available]
    receipt(client, headers, requested)
    result, = search("Requested brand")
    assert result["usable_stock"] == 20
    assert result["alternatives"] == []


def test_condition_lookup_filters_stock_and_inventory_staff_cannot_override_links(app, client):
    headers = login(client)
    linked = lookup_product(client, headers, "Linked product", conditions=["One condition", " Second condition "])
    expired = lookup_product(client, headers, "Expired product", conditions=["Second condition"])
    unrelated = lookup_product(client, headers, "Unrelated product", conditions=["Second condition variant"])
    lookup_product(client, headers, "Out of stock", conditions=["Second condition"])
    receipt(client, headers, linked, quantity=7)
    receipt(client, headers, unrelated)
    expired_batch(app, client, headers, expired)
    empty = receipt(client, headers, linked, number="Empty after sale", quantity=1).json["id"]
    sale = client.post("/api/sales", headers=headers, json={"batch_id": empty, "quantity": 1, "request_key": str(uuid4())})
    assert sale.status_code == 201

    staff = app.test_client()
    staff_headers = login(staff, "inventory")
    response = staff.get("/api/medicines/lookup", query_string={"mode": "condition", "q": "SECOND  condition"})
    assert response.status_code == 200
    assert [(row["id"], row["usable_stock"]) for row in response.json["medicines"]] == [(linked, 7)]
    assert staff.get("/api/medicines/lookup?mode=medicine&q=Linked+product").json["medicines"][0]["id"] == linked
    generic = staff.get("/api/medicines/lookup?mode=generic&q=test+ingr").json["medicines"]
    assert any(row["id"] == linked and row["usable_stock"] == 7 for row in generic)
    values = {"name": "Linked product", "category": "Updated category", "strength": "10 mg", "minimum_stock": 3}
    assert staff.put(f"/api/medicines/{linked}", headers=staff_headers, json=values).status_code == 200
    assert staff.put(f"/api/medicines/{linked}", headers=staff_headers, json={**values, "strength": "20 mg"}).status_code == 403
    assert staff.put(f"/api/medicines/{linked}", headers=staff_headers, json={**values, "conditions": []}).status_code == 403


def test_brand_variants_keep_unique_barcodes_and_independent_stock(client):
    headers = login(client)
    first = lookup_product(client, headers, "Simple", brand=" Example   Family ", barcode="001234")
    second = lookup_product(client, headers, "Extra", brand="Example Family", barcode="001235")
    receipt(client, headers, first, quantity=4)
    receipt(client, headers, second, quantity=9)
    products = {item["id"]: item for item in client.get("/api/medicines").json["medicines"]}
    assert [(products[key]["brand"], products[key]["barcode"], products[key]["usable_stock"]) for key in (first, second)] == [
        ("Example Family", "001234", 4), ("Example Family", "001235", 9)
    ]
    duplicate = client.post("/api/medicines", headers=headers, json={
        "name": "Other", "category": "Test", "strength": "10 mg", "minimum_stock": 0,
        "barcode": "001234",
    })
    assert duplicate.status_code == 409
    assert client.get("/api/dashboard").json["medicine_count"] == 1

    shampoo1 = lookup_product(client, headers, "Black Shine", brand="Sunsilk", family="Shampoo")
    shampoo2 = lookup_product(client, headers, "Soft & Smooth", brand="SUNSILK", family=" shampoo ")
    conditioner = lookup_product(client, headers, "Smooth", brand="Sunsilk", family="Conditioner")
    keys = {item["id"]: item["family_key"] for item in client.get("/api/medicines").json["medicines"]}
    assert keys[shampoo1] == keys[shampoo2] != keys[conditioner]
    assert client.get("/api/dashboard").json["medicine_count"] == 3


def test_prescription_register_requires_details_and_preserves_private_sale_snapshot(app, client):
    headers = login(client)
    med = lookup_product(client, headers, "Test restricted product", prescription_register=True)
    batch = receipt(client, headers, med, quantity=8).json["id"]
    sale = {"batch_id": batch, "quantity": 2, "request_key": str(uuid4())}
    assert client.post("/api/sales", headers=headers, json=sale).status_code == 400
    assert client.get(f"/api/batches?medicine_id={med}").json["batches"][0]["quantity"] == 8
    details = {
        "patient_name": "Example Patient",
        "patient_address": "Example Address",
        "collector_name": "Example Collector",
        "prescriber_name": "Example Prescriber",
        "prescription_reference": "Example reference",
        "prescription_date": date.today().isoformat(),
        "manufacturer": "Example Manufacturer",
        "verified": True,
    }
    recorded = client.post("/api/sales", headers=headers, json={**sale, "prescription": details})
    assert recorded.status_code == 201
    number = recorded.json["register_number"]
    repeated = client.post("/api/sales", headers=headers, json={**sale, "prescription": details})
    assert repeated.json == {"id": recorded.json["id"], "register_number": number, "replayed": True}
    assert client.post("/api/sales", headers=headers, json={
        **sale, "prescription": {**details, "collector_name": "Changed Collector"}
    }).status_code == 409
    entry, = client.get("/api/prescription-register").json["entries"]
    assert (entry["register_number"], entry["batch_quantity_received"], entry["batch_balance"], entry["quantity"]) == (number, 8, 6, 2)
    assert entry["collector_name"] == "Example Collector"
    assert "Example Patient" not in client.get("/api/reports?kind=sales").text
    assert "Example Patient" not in client.get("/api/movements").text
    staff = app.test_client()
    staff_headers = login(staff, "inventory")
    assert staff.get("/api/prescription-register").status_code == 403
    assert staff.put(f"/api/medicines/{med}", headers=staff_headers, json={
        "name": "Test restricted product", "category": "Test", "strength": "10 mg",
        "minimum_stock": 0, "prescription_register": False,
    }).status_code == 403


def test_staff_sales_use_the_selected_product_price(app, client):
    admin_headers = login(client)
    settings = {"near_expiry_days": 7, "reorder_days": 30}
    assert client.put("/api/settings", headers=admin_headers, json=settings).status_code == 200
    assert client.put(
        "/api/settings", headers=admin_headers, json={**settings, "discount_percent": "50"}
    ).status_code == 400

    product = {
        "name": "Test product", "category": "Example", "strength": "1 unit",
        "minimum_stock": 0, "unit_price": "10.01", "wholesale_price": "8.13",
    }
    med = client.post("/api/medicines", headers=admin_headers, json=product).json["id"]
    batch = receipt(client, admin_headers, med).json["id"]
    staff = app.test_client()
    staff_headers = login(staff, "pharmacist")
    assert staff.put("/api/settings", headers=staff_headers, json={
        **settings, "discount_percent": "50"
    }).status_code == 403
    inventory = app.test_client()
    inventory_headers = login(inventory, "inventory")
    assert inventory.put(
        f"/api/medicines/{med}", headers=inventory_headers, json={**product, "wholesale_price": "1"}
    ).status_code == 403

    quote = staff.get(f"/api/fefo/{med}").json
    retail = quote["pricing"]
    assert retail == {"unit_price_minor": 1001, "discount_bps": 0}
    assert quote["buyer_pricing"]["customer"] == retail
    wholesale = quote["buyer_pricing"]["shopkeeper"]
    assert wholesale == {"unit_price_minor": 813, "discount_bps": 0}
    payload = {"batch_id": batch, "quantity": 2, "request_key": str(uuid4())}
    assert staff.post("/api/sales", headers=staff_headers, json={
        **payload, "discount_percent": "90",
    }).status_code == 400
    assert staff.post("/api/sales", headers=staff_headers, json={
        **payload, "expected_pricing": {**retail, "discount_bps": 9000},
    }).status_code == 409

    assert staff.post("/api/sales", headers=staff_headers, json={
        **payload, "buyer_type": "other",
    }).status_code == 400
    customer_sale = staff.post("/api/sales", headers=staff_headers, json={
        **payload, "expected_pricing": retail, "buyer_type": "customer",
    })
    assert customer_sale.status_code == 201
    assert customer_sale.json["pricing"]["total_pkr"] == "20.02"
    sale_body = {
        **payload, "request_key": str(uuid4()), "expected_pricing": wholesale, "buyer_type": "shopkeeper",
    }
    assert staff.post("/api/sales", headers=staff_headers, json={
        **sale_body, "expected_pricing": retail,
    }).status_code == 409
    sale = staff.post("/api/sales", headers=staff_headers, json=sale_body)
    assert sale.status_code == 201, sale.json
    assert sale.json["pricing"] == {
        "unit_price_pkr": "8.13", "discount_percent": "0.00",
        "discount_pkr": "0.00", "total_pkr": "16.26",
    }
    retry = staff.post("/api/sales", headers=staff_headers, json=sale_body)
    assert retry.json["replayed"] and retry.json["pricing"] == sale.json["pricing"]
    assert staff.post("/api/sales", headers=staff_headers, json={
        **sale_body, "buyer_type": "customer", "expected_pricing": retail,
    }).status_code == 409
    assert client.get("/api/reports?kind=sales").json["rows"][0]["total_pkr"] == "16.26"
    assert client.get(f"/api/batches?medicine_id={med}").json["batches"][0]["quantity"] == 16

    unpriced = lookup_product(client, admin_headers, "Retail only", unit_price="10.00")
    unpriced_batch = receipt(client, admin_headers, unpriced).json["id"]
    assert staff.post("/api/sales", headers=staff_headers, json={
        "batch_id": unpriced_batch, "quantity": 1, "request_key": str(uuid4()), "buyer_type": "shopkeeper",
    }).status_code == 409


def test_checkout_saves_one_receipt_and_replays_without_deducting_stock_twice(app, client):
    headers = login(client)
    settings = {"near_expiry_days": 7, "reorder_days": 30, "filer_tax_percent": "2.50", "non_filer_tax_percent": "5.00"}
    products = [
        lookup_product(client, headers, "First product", unit_price="10.01", wholesale_price="8.13"),
        lookup_product(client, headers, "Second product", unit_price="35.00", wholesale_price="27.00", prescription_register=True),
    ]
    batch_ids = [receipt(client, headers, med, quantity=5).json["id"] for med in products]
    lines = [
        {
            "batch_id": batch, "quantity": quantity,
            "expected_pricing": client.get(f"/api/fefo/{med}").json["buyer_pricing"]["shopkeeper"],
        }
        for med, batch, quantity in zip(products, batch_ids, (2, 1))
    ]
    payload = {
        "request_key": str(uuid4()), "buyer_type": "shopkeeper", "items": lines,
        "tax_status": "filer", "expected_tax_bps": 250,
    }
    assert client.get("/api/sale-tax").json["rates"] == {"filer": None, "non_filer": None}
    assert client.post("/api/invoices", headers=headers, json=payload).status_code == 409
    assert client.put("/api/settings", headers=headers, json=settings).status_code == 200
    assert client.get("/api/sale-tax").json["rates"] == {"filer": 250, "non_filer": 500}
    assert client.post("/api/invoices", headers=headers, json={
        **payload, "expected_tax_bps": 500,
    }).status_code == 409
    missing = client.post("/api/invoices", headers=headers, json=payload)
    assert missing.status_code == 400
    assert client.get("/api/invoices").json["invoices"] == []
    assert [b["quantity"] for b in client.get("/api/batches").json["batches"]] == [5, 5]

    lines[1]["prescription"] = {
        "patient_name": "Private Patient", "patient_address": "Private Address",
        "collector_name": "Private Collector", "prescriber_name": "Private Prescriber",
        "prescription_reference": "Private Reference", "manufacturer": "Example Manufacturer",
        "prescription_date": date.today().isoformat(), "verified": True,
    }
    recorded = client.post("/api/invoices", headers=headers, json=payload)
    assert recorded.status_code == 201, recorded.json
    invoice = recorded.json["invoice"]
    assert (invoice["subtotal_pkr"], invoice["discount_pkr"], invoice["total_pkr"]) == ("43.26", "0.00", "44.34")
    assert (invoice["sale_price"], invoice["tax_status"], invoice["tax_percent"], invoice["tax_pkr"]) == (2, "filer", "2.50", "1.08")
    assert invoice["buyer_type"] == "shopkeeper"
    assert [line["name"] for line in invoice["items"]] == ["First product", "Second product"]
    assert invoice["items"][1]["register_number"] == client.get("/api/prescription-register").json["entries"][0]["register_number"]
    assert "Private" not in recorded.text

    assert client.put("/api/settings", headers=headers, json={**settings, "filer_tax_percent": "3.00"}).status_code == 200
    retry = client.post("/api/invoices", headers=headers, json=payload)
    assert retry.json == {"invoice": invoice, "replayed": True}
    assert [b["quantity"] for b in client.get("/api/batches").json["batches"]] == [3, 4]
    assert client.post("/api/invoices", headers=headers, json={
        **payload, "buyer_type": "customer",
    }).status_code == 409
    lines[0]["quantity"] = 3
    assert client.post("/api/invoices", headers=headers, json=payload).status_code == 409
    assert client.get(f"/api/invoices/{invoice['number']}").json["invoice"] == invoice
    assert client.get("/api/invoices").json["invoices"][0]["number"] == invoice["number"]
    for query in ("second+product", f"%23{invoice['number']}"):
        assert client.get(f"/api/invoices?q={query}").json["invoices"][0]["number"] == invoice["number"]
    assert client.get("/api/invoices?q=unknown").json["invoices"] == []
    assert client.get("/api/invoices?buyer_type=customer").json["invoices"] == []
    assert client.get("/api/invoices?buyer_type=shopkeeper").json["invoices"][0]["tax_status"] == "filer"
    rows = client.get("/api/reports?kind=sales").json["rows"]
    assert sum(round(float(row["tax_pkr"]) * 100) for row in rows) == 108
    assert {row["invoice_number"] for row in client.get("/api/reports?kind=sales").json["rows"]} == {invoice["number"]}
    inventory_client = app.test_client()
    inventory_headers = login(inventory_client, "inventory")
    assert inventory_client.get("/api/invoices").status_code == 403
    assert inventory_client.post("/api/invoices", headers=inventory_headers, json=payload).status_code == 403


def test_checkout_rolls_back_if_a_later_line_has_insufficient_stock(client):
    headers = login(client)
    products = [
        lookup_product(client, headers, name, unit_price="10")
        for name in ("First product", "Second product")
    ]
    items = []
    for med, quantity in zip(products, (1, 3)):
        batch = receipt(client, headers, med, quantity=2).json["id"]
        items.append({
            "batch_id": batch, "quantity": quantity,
            "expected_pricing": client.get(f"/api/fefo/{med}").json["pricing"],
        })
    response = client.post("/api/invoices", headers=headers, json={
        "request_key": str(uuid4()), "items": items,
    })
    assert response.status_code == 409
    assert client.get("/api/invoices").json["invoices"] == []
    assert [row["quantity"] for row in client.get("/api/batches").json["batches"]] == [2, 2]
    assert client.get("/api/reports?kind=sales").json["rows"] == []


def test_dashboard_tracks_net_sales_stock_alerts_and_recent_activity(app, client):
    headers = login(client)
    product = lookup_product(client, headers, "In stock", unit_price="100.00", wholesale_price="80.00")
    batch = receipt(client, headers, product).json["id"]
    no_usable_stock = lookup_product(client, headers, "Expired stock")
    expired_batch(app, client, headers, no_usable_stock)
    quote = client.get(f"/api/fefo/{product}").json["buyer_pricing"]["shopkeeper"]
    bill = client.post("/api/invoices", headers=headers, json={
        "request_key": str(uuid4()), "buyer_type": "shopkeeper", "items": [{
            "batch_id": batch, "quantity": 1,
            "expected_pricing": quote,
        }],
    })
    assert bill.status_code == 201
    sale = client.post("/api/sales", headers=headers, json={
        "batch_id": batch, "quantity": 1, "request_key": str(uuid4()),
    })
    assert sale.status_code == 201
    yesterday = date.today() - timedelta(days=1)
    with app.app_context():
        db.session.get(Sale, sale.json["id"]).created_at = (
            datetime.combine(yesterday, time(12)).astimezone(timezone.utc)
        )
        db.session.commit()

    overview = client.get("/api/dashboard").json
    assert overview["out_of_stock_count"] == 1
    assert overview["expired_count"] == 1
    assert overview["sold_today"] == 1
    assert overview["sales_summary"]["bills_today"] == 1
    days = overview["sales_summary"]["days"]
    assert len(days) == 7
    assert days[-2:] == [
        {"date": yesterday.isoformat(), "net_pkr": "100.00"},
        {"date": date.today().isoformat(), "net_pkr": "80.00"},
    ]
    assert [item["kind"] for item in overview["recent_activity"]] == [
        "sold", "sold", "received", "received",
    ]
    assert all(item["created_at"].endswith("+00:00") for item in overview["recent_activity"])
    inventory = app.test_client()
    login(inventory, "inventory")
    assert inventory.get("/api/dashboard").json["sales_summary"] is None



def test_demo_opening_stock_is_usable(app, client):
    app.config["DEMO_INVENTORY"] = True
    with app.app_context():
        seed_demo_inventory()
        seed_demo_inventory()
        medicines = db.session.scalar(db.select(db.func.count(Medicine.id)))
        batches, units = db.session.execute(
            db.select(db.func.count(Batch.id), db.func.sum(Batch.quantity))
        ).one()
        assert batches == medicines == 25_000
    login(client)
    summary = client.get("/api/dashboard?summary=1").json
    assert summary["total_medicines"] == 25_000 and summary["usable_units"] == units
    assert summary["out_of_stock_count"] == summary["expired_count"] == 0
    assert summary["near_expiry_count"] > 0
    assert client.get("/api/usable-stock").json["total"] == medicines


def test_offline_catalog_search_keeps_live_stock_empty(client):
    login(client)
    overview = client.get("/api/dashboard").json
    assert overview["reference_medicines"] == 25188
    assert overview["total_medicines"] == overview["usable_units"] == 0
    for mode, query in (("medicine", "Panadol"), ("generic", "Paracetamol"), ("condition", "Fever")):
        result = client.get("/api/medicine-registry", query_string={"mode": mode, "q": query})
        assert result.status_code == 200
        assert any("panadol" in row["name"].casefold() for row in result.json["products"]) or (
            mode == "generic" and all("paracetamol" in row["composition"].casefold() for row in result.json["products"])
        )
    assert client.get("/api/medicine-registry?mode=condition&q=Invented+indication").json["total"] == 0

    assert client.get("/api/batches").json["batches"] == []
    assert client.get("/api/medicines").json["medicines"] == []


def test_usable_stock_breakdown_drives_dashboard_total(app, client):
    headers = login(client)
    first = lookup_product(client, headers, "Medicine with two usable batches")
    old = expired_batch(app, client, headers, first, number="EXPIRED", quantity=100)
    earliest = receipt(client, headers, first, number="NEXT", offset=1, quantity=4).json["id"]
    later = receipt(client, headers, first, number="LATER", offset=30, quantity=10).json["id"]
    receipt(client, headers, first, number="ARCHIVED", quantity=70)
    second = lookup_product(client, headers, "Medicine without usable stock")
    expired_batch(app, client, headers, second, number="ONLY-EXPIRED")
    third = lookup_product(client, headers, "Medicine with usable stock")
    receipt(client, headers, third, number="GOOD", quantity=3)
    with app.app_context():
        archived = db.session.scalar(db.select(Batch).where(Batch.number == "ARCHIVED"))
        archived.archived = True
        db.session.commit()

    dashboard = client.get("/api/dashboard").json
    assert dashboard["usable_units"] == 17
    assert dashboard["total_medicines"] == 3  # Includes the medicine with only expired stock.
    assert [(item["id"], item["units"]) for item in dashboard["usable_stock"]] == [(first, 14), (third, 3)]
    assert [row["id"] for row in dashboard["usable_stock"][0]["batches"]] == [earliest, later]
    assert all(old != row["id"] for item in dashboard["usable_stock"] for row in item["batches"])

    summary = client.get("/api/dashboard?summary=1").json
    assert summary["usable_units"] == 17 and "usable_stock" not in summary
    stock = client.get("/api/usable-stock?page=1").json
    assert stock["total"] == 2 and stock["rows"] == dashboard["usable_stock"]

    sale = client.post("/api/sales", headers=headers, json={
        "batch_id": earliest, "quantity": 2, "request_key": str(uuid4()),
    })
    assert sale.status_code == 201
    assert client.get("/api/dashboard?summary=1").json["usable_units"] == 15



def test_medicines_open_as_one_paginated_list(client):
    headers = login(client)
    first = client.get("/api/medicine-list").json
    assert first["total"] == 25188 and len(first["medicines"]) == 10
    assert not any(row["medicine_id"] for row in first["medicines"])
    second = client.get("/api/medicine-list?page=2").json
    assert second["page"] == 2
    assert second["medicines"][0] != first["medicines"][0]
    product_id = lookup_product(client, headers, "Panadol Tablet",
                                generic_name="PARACETAMOL ", conditions=["Fever"])
    receipt(client, headers, product_id, quantity=36)

    overview = client.get("/api/dashboard").json
    assert overview["total_medicines"] == 1
    assert client.get("/api/medicine-list").json["total"] == 25188
    by_name = client.get("/api/medicine-list?mode=medicine&q=Panad").json["medicines"]
    assert len([row for row in by_name if row["name"] == "Panadol Tablet"]) == 1
    assert (by_name[0]["medicine_id"], by_name[0]["usable_units"]) == (product_id, 36)
    assert client.get("/api/medicine-list?stock=in&mode=generic&q=PARACETAMOL").json["medicines"][0]["medicine_id"] == product_id
    assert client.get("/api/medicine-list?stock=in&mode=condition&q=fever").json["medicines"][0]["medicine_id"] == product_id
    assert client.get("/api/medicine-list?stock=out").json["total"] == 0


@pytest.mark.parametrize(("scheme", "status", "bps", "tax"), [
    ("236h", "filer", 50, "0.50"),
    ("236h", "non_filer", 250, "2.50"),
    ("236g", "filer", 10, "0.10"),
    ("236g", "non_filer", 200, "2.00"),
])
def test_fbr_business_sale_saves_printable_invoice(client, scheme, status, bps, tax):
    headers = login(client)
    product = lookup_product(
        client, headers, "Business-sale test medicine", unit_price="120.00", wholesale_price="100.00"
    )
    batch = receipt(client, headers, product, quantity=2).json["id"]
    quote = client.get(f"/api/fefo/{product}").json["buyer_pricing"]["shopkeeper"]
    tables = client.get("/api/sale-tax").json
    assert tables["schemes"][scheme]["rates"][status] == bps
    values = {
        "request_key": str(uuid4()),
        "buyer_type": "shopkeeper",
        "tax_status": status,
        "tax_scheme": scheme,
        "expected_tax_bps": bps,
        "items": [{"batch_id": batch, "quantity": 1, "expected_pricing": quote}],
    }
    assert client.post("/api/invoices", headers=headers, json={**values, "buyer_type": "customer"}).status_code == 400
    assert client.post("/api/invoices", headers=headers, json={**values, "expected_tax_bps": bps + 1}).status_code == 409
    result = client.post("/api/invoices", headers=headers, json=values)
    assert result.status_code == 201
    invoice = result.json["invoice"]
    assert invoice["tax_scheme"] == scheme and invoice["tax_pkr"] == tax
    assert client.get(f'/api/invoices/{invoice["number"]}').json["invoice"] == invoice
    assert client.post("/api/invoices", headers=headers, json=values).json["replayed"]
    assert client.get(f"/api/fefo/{product}").json["batch"]["quantity"] == 1


def test_audit_exact_receipt_retry_and_historical_identity(app, client):
    h = login(client)
    med = medicine(client, h)
    today = date.today()
    payload = dict(medicine_id=med, number="Audit", quantity=31,
                   purchase_date=today.isoformat(), expiry_date=(today + timedelta(days=20)).isoformat(),
                   manufacturing_date=(today - timedelta(days=10)).isoformat(), tax_category="STANDARD-RATED", request_key=str(uuid4()))
    result = client.post("/api/receipts", headers=h, json=payload)
    assert result.status_code == 201
    batch = result.json["id"]
    changed = {k: v for k, v in payload.items() if k != "manufacturing_date"}
    assert client.post("/api/receipts", headers=h, json=changed).status_code == 409
    quote = client.get(f"/api/fefo/{med}").json["pricing"]
    sale = dict(batch_id=batch, quantity=31, request_key=str(uuid4()), expected_pricing=quote)
    assert client.post("/api/sales", headers=h, json=sale).status_code == 201
    assert client.post("/api/sales", headers=h, json={**sale, "expected_pricing": {**quote, "unit_price_minor": 42}}).status_code == 409
    assert client.get("/api/medicines").json["medicines"][0]["reorder_quantity"] == 31
    with app.app_context():
        db.session.get(Medicine, med).name = "Renamed"
        db.session.commit()
    rows = client.get("/api/reports?kind=sales").json["rows"]
    assert rows[0]["medicine"] == "Paracetamol"
    assert rows[0]["medicine_id"] == med and rows[0]["identity_source"] == "recorded"
    assert all(row["medicine"] == "Paracetamol" for row in client.get("/api/movements").json["movements"])


def test_audit_fefo_balances_and_stock_filters(app, client):
    h = login(client)
    med = medicine(client, h)
    expired_batch(app, client, h, med, number="Expired")
    early = receipt(client, h, med, offset=1, number="Early", quantity=2).json["id"]
    later = receipt(client, h, med, offset=5, number="Later", quantity=3).json["id"]
    assert [b["id"] for b in client.get(f"/api/fefo/{med}").json["batches"]] == [early, later]
    assert client.post("/api/sales", headers=h, json=dict(batch_id=early, quantity=2, request_key=str(uuid4()))).status_code == 201
    assert [b["id"] for b in client.get("/api/batches?stock=usable").json["batches"]] == [later]
    assert client.get("/api/batches?stock=invalid").status_code == 400
    alerts = client.get("/api/batches?stock=available&status=near_expiry").json["batches"]
    assert len(alerts) == client.get("/api/dashboard").json["near_expiry_count"] == 1


def test_audit_csv_headers_and_pharmacy_midnight(app, client):
    from app.calendar import local_midnight_utc, pharmacy_today
    h = login(client)
    for kind in ("stock", "expiry", "sales"):
        data = client.get(f"/api/reports?kind={kind}&format=csv").data.decode()
        assert data.startswith("id,") and len(data.splitlines()) == 1
    med = medicine(client, h)
    batch = receipt(client, h, med, quantity=20).json["id"]
    day = pharmacy_today()
    for minutes in (-1, 0, 60, 300):
        sale = client.post("/api/sales", headers=h, json=dict(batch_id=batch, quantity=1, request_key=str(uuid4())))
        assert sale.status_code == 201
        with app.app_context():
            db.session.get(Sale, sale.json["id"]).created_at = local_midnight_utc(day) + timedelta(minutes=minutes)
            db.session.commit()
    rows = client.get(f"/api/reports?kind=sales&from={day}&to={day}").json["rows"]
    assert len(rows) == client.get("/api/dashboard").json["sold_today"] == 3


def test_audit_catalog_import_has_stable_identity(client):
    h = login(client, "inventory")
    rows = client.get("/api/medicine-list?stock=unrecorded").json["medicines"]
    ref = rows[0]["reference"]
    item = dict(name=ref["name"][:120], category="Medicine", strength="Pack A",
                minimum_stock=5, reference_key=ref["reference_key"])
    assert client.post("/api/medicines", headers=h, json=item).status_code == 201
    assert client.post("/api/medicines", headers=h, json=item).status_code == 409
    assert not any(r["reference"]["reference_key"] == ref["reference_key"] for r in client.get("/api/medicine-list?stock=unrecorded").json["medicines"])
    assert client.post("/api/medicines", headers=h, json={**item, "reference_key": "bad"}).status_code == 400


def test_audit_unhealthy_limiter(tmp_path, monkeypatch):
    from app.extensions import limiter
    app = create_app({"TESTING": True, "SECRET_KEY": "test", "RATELIMIT_ENABLED": True,
                      "RATELIMIT_STORAGE_URI": "memory://", "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'health.db'}"})
    client = app.test_client()
    assert client.get("/api/health").status_code == 200
    with app.app_context():
        monkeypatch.setattr(limiter.storage, "check", lambda: False)
    assert client.get("/api/health").status_code == 503


def test_audit_variant_correction_requires_explicit_confirmation(client):
    h = login(client)
    med = medicine(client, h)
    assert receipt(client, h, med).status_code == 201
    values = dict(name="Corrected label", category="Analgesic", strength="500 mg", minimum_stock=10)
    assert client.put(f"/api/medicines/{med}", headers=h, json=values).status_code == 409
    assert client.put(f"/api/medicines/{med}", headers=h, json={**values, "identity_correction": True}).status_code == 200
    assert client.get("/api/movements").json["movements"][0]["medicine"] == "Paracetamol"
