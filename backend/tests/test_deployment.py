from flask import request
from app import create_app
from app.extensions import db, password_hasher
from app.models import User


def test_bootstrap_creates_admin_once(tmp_path, monkeypatch):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "SQLALCHEMY_DATABASE_URI": f'sqlite:///{tmp_path / "bootstrap.db"}',
            "RATELIMIT_ENABLED": False,
        }
    )
    with app.app_context():
        db.create_all()
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "owner@example.test")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "Initial test password 123!")
    runner = app.test_cli_runner()
    result = runner.invoke(args=["bootstrap-admin"])
    assert result.exit_code == 0
    assert "Initial test password" not in result.output
    with app.app_context():
        user = db.session.scalar(db.select(User))
        original = user.password_hash
        assert user.role == "admin"
        assert password_hasher.verify(original, "Initial test password 123!")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "Changed test password 123!")
    assert runner.invoke(args=["bootstrap-admin"]).exit_code == 0
    with app.app_context():
        assert db.session.scalar(db.select(User)).password_hash == original
        assert db.session.query(User).count() == 1


def test_bootstrap_rejects_missing_credentials(tmp_path, monkeypatch):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "SQLALCHEMY_DATABASE_URI": f'sqlite:///{tmp_path / "empty.db"}',
            "RATELIMIT_ENABLED": False,
        }
    )
    with app.app_context():
        db.create_all()
    monkeypatch.delenv("INITIAL_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("INITIAL_ADMIN_PASSWORD", raising=False)
    assert app.test_cli_runner().invoke(args=["bootstrap-admin"]).exit_code != 0
    with app.app_context():
        assert db.session.query(User).count() == 0


def test_trusted_proxy_preserves_https_and_client_address():
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "TRUST_PROXY": True,
            "RATELIMIT_ENABLED": False,
        }
    )

    @app.get("/proxy-check")
    def proxy_check():
        return {
            "secure": request.is_secure,
            "address": request.remote_addr,
            "host": request.host,
        }

    response = app.test_client().get(
        "/proxy-check",
        headers={
            "X-Forwarded-For": "192.0.2.10",
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "untrusted.example",
        },
    )
    assert response.json == {
        "secure": True,
        "address": "192.0.2.10",
        "host": "localhost",
    }
