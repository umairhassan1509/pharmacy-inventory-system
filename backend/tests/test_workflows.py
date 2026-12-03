from datetime import date, timedelta
from uuid import uuid4
import pytest
from app import create_app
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
            "purchase_date": (date.today() - timedelta(days=100)).isoformat(),
            "expiry_date": (date.today() + timedelta(days=offset)).isoformat(),
            "request_key": key or str(uuid4()),
        },
    )


def test_csrf_login_hash_and_logout(app, client):
    assert client.get("/api/medicines").status_code == 401
    assert client.post("/api/auth/login", json={}).status_code == 400
    headers = login(client)
    with app.app_context():
        assert db.session.get(User, 1).password_hash.startswith("$argon2id$")
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/medicines").status_code == 401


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
    expired = receipt(client, h, med, offset=-1, number="EX").json["id"]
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


def test_validation_and_filters(client):
    h = login(client)
    med = medicine(client, h)
    assert receipt(client, h, med, quantity=-5).status_code == 400
    assert receipt(client, h, med, quantity=True).status_code == 400
    receipt(client, h, med, offset=-1, number="X")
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


def test_medicine_lookup_matches_only_recorded_formulation_in_usable_stock(client):
    headers = login(client)
    requested = lookup_product(client, headers, "Requested brand")
    available = lookup_product(client, headers, "Available generic", route="oral")
    expired = lookup_product(client, headers, "Expired generic")
    receipt(client, headers, expired, offset=-1)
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

    assert search("Request") == []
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
    receipt(client, headers, expired, offset=-1)
    empty = receipt(client, headers, linked, number="Empty after sale", quantity=1).json["id"]
    sale = client.post("/api/sales", headers=headers, json={"batch_id": empty, "quantity": 1, "request_key": str(uuid4())})
    assert sale.status_code == 201

    staff = app.test_client()
    staff_headers = login(staff, "inventory")
    response = staff.get("/api/medicines/lookup", query_string={"mode": "condition", "q": "SECOND  condition"})
    assert response.status_code == 200
    assert [(row["id"], row["usable_stock"]) for row in response.json["medicines"]] == [(linked, 7)]
    assert staff.get("/api/medicines/lookup?mode=medicine&q=Linked+product").status_code == 403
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


def test_admin_sets_discount_and_staff_sales_use_the_saved_value(app, client):
    admin_headers = login(client)
    settings = {"near_expiry_days": 7, "reorder_days": 30, "discount_percent": "12.50"}
    assert client.get("/api/settings").json["discount_percent"] == "0.00"
    assert client.put("/api/settings", headers=admin_headers, json=settings).status_code == 200
    assert client.put(
        "/api/settings", headers=admin_headers, json={**settings, "discount_percent": "100.01"}
    ).status_code == 400
    assert client.get("/api/settings").json["discount_percent"] == "12.50"

    product = {
        "name": "Test product", "category": "Example", "strength": "1 unit",
        "minimum_stock": 0, "unit_price": "10.01",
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
        f"/api/medicines/{med}", headers=inventory_headers, json={**product, "unit_price": "1"}
    ).status_code == 403

    quote = staff.get(f"/api/fefo/{med}").json["pricing"]
    assert quote == {"unit_price_minor": 1001, "discount_bps": 1250}
    payload = {"batch_id": batch, "quantity": 2, "request_key": str(uuid4())}
    assert staff.post("/api/sales", headers=staff_headers, json={
        **payload, "discount_percent": "90",
    }).status_code == 400
    assert staff.post("/api/sales", headers=staff_headers, json={
        **payload, "expected_pricing": {**quote, "discount_bps": 9000},
    }).status_code == 409

    sale = staff.post("/api/sales", headers=staff_headers, json={**payload, "expected_pricing": quote})
    assert sale.status_code == 201
    assert sale.json["pricing"] == {
        "unit_price_pkr": "10.01", "discount_percent": "12.50",
        "discount_pkr": "2.50", "total_pkr": "17.52",
    }
    assert client.put(
        "/api/settings", headers=admin_headers, json={**settings, "discount_percent": "20"}
    ).status_code == 200
    assert staff.post("/api/sales", headers=staff_headers, json={
        **payload, "request_key": str(uuid4()), "expected_pricing": quote,
    }).status_code == 409
    retry = staff.post("/api/sales", headers=staff_headers, json={**payload, "expected_pricing": quote})
    assert retry.json["replayed"] and retry.json["pricing"] == sale.json["pricing"]
    assert client.get("/api/reports?kind=sales").json["rows"][0]["total_pkr"] == "17.52"
    assert client.get(f"/api/batches?medicine_id={med}").json["batches"][0]["quantity"] == 18

    unpriced = medicine(client, admin_headers)
    unpriced_batch = receipt(client, admin_headers, unpriced).json["id"]
    assert staff.post("/api/sales", headers=staff_headers, json={
        "batch_id": unpriced_batch, "quantity": 1, "request_key": str(uuid4()),
    }).status_code == 409
