"""Host the existing Flask and React application in a Windows desktop window."""

from contextlib import contextmanager
from datetime import date, timedelta
import logging
import msvcrt
import os
import secrets
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, simpledialog
from uuid import uuid4

import click
from flask_migrate import upgrade
from sqlalchemy import inspect
from waitress import create_server
import webview

from app import create_app
from app.cli import create_administrator
from app.demo_inventory import seed_demo_inventory
from app.extensions import db
from app.models import Batch, Invoice, Medicine, Settings, User
from actions import DesktopActions
from database import LocalDatabase
from expiry_alerts import schedule_expiry_check, show_expiry_notice

DEMO_PROFILE = "Demo25000"
DEMO_PROFILES = {DEMO_PROFILE, "Demo10000", "Demo"}


class InstanceRunning(RuntimeError):
    pass


def resources():
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS), Path(sys.executable).parent / "mysql"
    root = Path(__file__).resolve().parent.parent
    return root, root / "desktop" / "payload" / "mysql"


@contextmanager
def only_instance(home):
    with (home / "app.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise InstanceRunning("Pharmacy Inventory is already open.") from error
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def setup_admin(app):
    with app.app_context():
        if db.session.scalar(db.select(User.id).limit(1)) is not None:
            return True
    root = tk.Tk()
    root.withdraw()
    title = "Create the pharmacy administrator"
    try:
        fields = (("name", "Full name", ""), ("email", "Email address", ""),
                  ("password", "Password (at least 12 characters)", "*"))
        while True:
            values = {}
            for key, prompt, mask in fields:
                value = simpledialog.askstring(title, prompt, parent=root, show=mask)
                if value is None:
                    return False
                values[key] = value
            confirm = simpledialog.askstring(title, "Confirm password", parent=root, show="*")
            if confirm is None:
                return False
            if confirm != values["password"]:
                messagebox.showerror(title, "The passwords do not match.", parent=root)
                continue
            try:
                with app.app_context():
                    create_administrator(**values)
                return True
            except click.ClickException as error:
                messagebox.showerror(title, error.format_message(), parent=root)
    finally:
        root.destroy()


def make_app(database, bundle, *, migrate_schema=True):
    app = create_app({
        "SECRET_KEY": database.credentials["session"],
        "SQLALCHEMY_DATABASE_URI": database.url,
        "TRUST_PROXY": False,
        "SESSION_COOKIE_SECURE": False,
        "RATELIMIT_STORAGE_URI": "memory://",
        "TRUSTED_HOSTS": ["127.0.0.1"],
        "DESKTOP_BACKUP": database.dump,
        "DEMO_INVENTORY": database.home.name in DEMO_PROFILES,
    })
    app.static_folder = str(bundle / "frontend" / "dist")
    if not (Path(app.static_folder) / "index.html").is_file():
        raise RuntimeError("The desktop installation is missing the application screens.")
    if migrate_schema:
        with app.app_context():
            upgrade(directory=str(bundle / "backend" / "migrations"))
    return app


def hide_title_bar_icon(window):
    window.native.ShowIcon = False


def open_window(app, home):
    if not setup_admin(app):
        return
    if app.config["DEMO_INVENTORY"]:
        with app.app_context():
            seed_demo_inventory()
    if home.name == "Data":
        Thread(target=schedule_expiry_check, args=(home,), daemon=True).start()
    server = create_server(app, host="127.0.0.1", port=0, threads=4, asyncore_loop_timeout=1)
    worker = Thread(target=server.run, daemon=True)
    worker.start()
    try:
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["ALLOW_FILE_URLS"] = False
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
        title = "Pharmacy Inventory" if app.config["DEMO_INVENTORY"] else {
            "Recovery": "Recovered backup",
        }.get(home.name, "")
        actions = DesktopActions()
        window = webview.create_window(
            title, f"http://127.0.0.1:{server.effective_port}",
            width=1200, height=800, min_size=(550, 480), js_api=actions,
        )
        actions._attach(window)
        window.events.before_show += hide_title_bar_icon
        webview.start(gui="edgechromium", private_mode=False, storage_path=str(home / "webview"))
    finally:
        server.close()
        worker.join(timeout=10)
        server.task_dispatcher.shutdown()


def install_recovery_profile(bundle, distribution, home, backup):
    with TemporaryDirectory(prefix="restore-", dir=home.parent) as directory:
        staged = Path(directory) / "Recovery"
        staged.mkdir()
        with LocalDatabase(distribution, staged) as database, backup.open("rb") as source:
            database.restore(source)
            app = make_app(database, bundle)
            with app.app_context():
                if not inspect(db.engine).has_table("invoice") or db.session.get(Settings, 1) is None:
                    raise RuntimeError("The backup does not contain a usable pharmacy database.")
                if db.session.scalar(db.select(User.id).where(User.role == "admin", User.active.is_(True)).limit(1)) is None:
                    raise RuntimeError("The backup does not contain an active pharmacy administrator.")
                db.session.remove()
                db.engine.dispose()
        staged.rename(home)


def open_recovery(bundle, distribution, home):
    if not home.exists():
        root = tk.Tk()
        root.withdraw()
        try:
            backup = filedialog.askopenfilename(
                parent=root, title="Choose a Pharmacy Inventory database backup",
                filetypes=[("Pharmacy Inventory backup", "*.sql")],
            )
        finally:
            root.destroy()
        if not backup:
            return
        install_recovery_profile(bundle, distribution, home, Path(backup))
    with only_instance(home), LocalDatabase(distribution, home) as database:
        open_window(make_app(database, bundle), home)


def check_desktop_expiry(bundle, distribution, home):
    try:
        with only_instance(home), LocalDatabase(distribution, home) as database:
            show_expiry_notice(make_app(database, bundle), home)
    except InstanceRunning:
        # Reuse the running app's localhost database when a counter is open.
        port_file = home / "active-mysql-port"
        if port_file.exists():
            database = LocalDatabase(distribution, home)
            database.port = int(port_file.read_text(encoding="ascii"))
            show_expiry_notice(make_app(database, bundle, migrate_schema=False), home)


def verify_backup_restore(app, database, bundle, distribution):
    models = (User, Medicine, Batch, Invoice)
    with app.app_context():
        expected = [db.session.scalar(db.select(db.func.count(model.id))) for model in models]
    with TemporaryDirectory(dir=database.home.parent) as directory:
        backup = Path(directory) / "verify.sql"
        with backup.open("w+b") as destination:
            database.dump(destination)
        home = Path(directory) / "Recovery"
        install_recovery_profile(bundle, distribution, home, backup)
        with LocalDatabase(distribution, home) as recovered:
            recovered_app = make_app(recovered, bundle)
            with recovered_app.app_context():
                assert [db.session.scalar(db.select(db.func.count(model.id))) for model in models] == expected
                db.session.remove()
                db.engine.dispose()


def verify_install(app):
    """Exercise the packaged offline app using only the isolated verification database."""
    client = app.test_client()
    base_url = "http://127.0.0.1"
    assert client.get("/api/health", base_url=base_url).json == {"status": "ok"}
    assert b'<div id="root">' in client.get("/", base_url=base_url).data
    logo = client.get("/pharmacy-logo.webp", base_url=base_url)
    assert logo.status_code == 200 and logo.data[:4] == b"RIFF" and logo.data[8:12] == b"WEBP", (
        "The packaged startup logo is missing or invalid."
    )
    email = "desktop-verification@example.test"
    password = secrets.token_urlsafe(24)
    with app.app_context():
        existing = db.session.scalar(db.select(User).where(User.email == email))
        if existing is None:
            create_administrator(email=email, name="Desktop verification", password=password)
        else:
            from app.extensions import password_hasher

            existing.password_hash = password_hasher.hash(password)
            db.session.commit()

    session = client.get("/api/auth/session", base_url=base_url)
    csrf = session.json["csrf_token"]
    login = client.post("/api/auth/login", base_url=base_url,
                        json={"email": email, "password": password}, headers={"X-CSRFToken": csrf})
    assert login.status_code == 200
    headers = {"X-CSRFToken": login.json["csrf_token"]}
    medicines = client.get("/api/medicines", base_url=base_url).json["medicines"]
    assert all(not item["name"].lower().startswith("demo ") for item in medicines)
    catalog = client.get("/api/medicine-registry", base_url=base_url)
    assert catalog.status_code == 200 and catalog.json["total"] == 25188
    assert len(catalog.json["products"]) == 25
    medicine_name = "Desktop verification medicine"
    previous = next((item for item in medicines if item["name"] == medicine_name), None)
    overview = client.get("/api/dashboard", base_url=base_url).json
    if previous:
        assert previous["usable_stock"] == 5
        assert overview["usable_units"] == 5
        return
    assert overview["usable_units"] == 0
    assert overview["usable_stock"] == []
    medicine = client.post("/api/medicines", base_url=base_url, headers=headers,
                           json={"name": medicine_name, "strength": "500 mg",
                                 "category": "Test", "minimum_stock": 10, "unit_price": "100"})
    assert medicine.status_code == 201
    receipt = client.post("/api/receipts", base_url=base_url, headers=headers, json={
        "medicine_id": medicine.json["id"], "number": "DESKTOP-1", "quantity": 20,
        "purchase_date": date.today().isoformat(),
        "manufacturing_date": (date.today() - timedelta(days=30)).isoformat(),
        "expiry_date": (date.today() + timedelta(days=30)).isoformat(),
        "tax_category": "EXEMPT",
        "request_key": str(uuid4()),
    })
    assert receipt.status_code == 201
    quote = client.get(f"/api/fefo/{medicine.json['id']}", base_url=base_url).json
    batch = quote["batch"]
    assert batch["manufacturing_date"] == (date.today() - timedelta(days=30)).isoformat()
    history = client.get("/api/movements", base_url=base_url).json
    assert history["movements"][0]["tax_category"] == "EXEMPT"
    checkout = client.post("/api/invoices", base_url=base_url, headers=headers, json={
        "items": [{"batch_id": batch["id"], "quantity": 5, "expected_pricing": quote["pricing"]}],
        "request_key": str(uuid4()),
    })
    assert checkout.status_code == 201, checkout.json
    invoice = checkout.json["invoice"]
    assert invoice["buyer_type"] == "customer" and invoice["total_pkr"] == "500.00"
    saved = client.get(f"/api/invoices/{invoice['number']}", base_url=base_url)
    assert saved.json["invoice"] == invoice

    sale = client.post("/api/sales", base_url=base_url, headers=headers, json={
        "batch_id": receipt.json["id"], "quantity": 10, "request_key": str(uuid4()),
    })
    assert sale.status_code == 201
    report = client.get("/api/reports?kind=stock&format=csv", base_url=base_url)
    assert report.status_code == 200 and medicine_name.encode() in report.data


def main():
    verify = sys.argv[1:] == ["--verify-install"]
    demo = sys.argv[1:] in (["--demo"], ["--practice"])
    check_expiry = sys.argv[1:] == ["--check-expiry"]
    recover = sys.argv[1:] == ["--open-recovery"]
    profile = "Verification" if verify else DEMO_PROFILE if demo else "Data"
    if sys.argv[1:] == ["--legacy-demo"]:
        profile = "Demo"
    elif sys.argv[1:] == ["--demo-10000"]:
        profile = "Demo10000"
    home = Path(os.environ["LOCALAPPDATA"]) / "PharmacyInventory" / profile
    if check_expiry and not (home / "mysql-provisioned").exists():
        return 0
    home.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=home / "desktop.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        bundle, distribution = resources()
        if recover:
            open_recovery(bundle, distribution, home.parent / "Recovery")
            return 0
        if check_expiry:
            check_desktop_expiry(bundle, distribution, home)
            return 0
        with only_instance(home), LocalDatabase(distribution, home) as database:
            app = make_app(database, bundle)
            if verify:
                verify_install(app)
                marker = home / "backup-verified"
                if not marker.exists():
                    verify_backup_restore(app, database, bundle, distribution)
                    marker.touch()
            else:
                port_file = home / "active-mysql-port"
                port_file.write_text(str(database.port), encoding="ascii")
                try:
                    open_window(app, home)
                finally:
                    port_file.unlink(missing_ok=True)
        return 0
    except Exception as error:
        logging.exception("Desktop startup failed")
        if verify:
            with (home / "verification-error.log").open("a", encoding="utf-8") as diagnostic:
                traceback.print_exc(file=diagnostic)
        if not verify and not check_expiry:
            messagebox.showerror("Pharmacy Inventory", f"{error}\n\nDetails: {home / 'desktop.log'}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
