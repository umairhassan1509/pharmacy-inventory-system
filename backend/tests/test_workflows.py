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
