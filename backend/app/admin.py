import re
from datetime import date
from tempfile import TemporaryFile
from flask import Blueprint, abort, current_app, g, jsonify, send_file
from .extensions import db, password_hasher
from .models import Settings, User
from .pricing import TAX_FIELDS, display_amount, hundredths
from .security import ROLES, roles_required
from .validation import body, integer, text

admin = Blueprint("admin", __name__, url_prefix="/api")


def validate_password(data):
    value = data.get("password")
    if not isinstance(value, str) or not 12 <= len(value) <= 128:
        abort(400, "Password must contain 12 to 128 characters.")
    return value


@admin.get("/users")
@roles_required("admin")
def users():
    return jsonify(
        users=[
            u.public() for u in db.session.scalars(db.select(User).order_by(User.name))
        ]
    )


@admin.route("/users", methods=["POST"])
@admin.route("/users/<int:user_id>", methods=["PUT"])
@roles_required("admin")
def save_user(user_id=None):
    data = body()
    # Serialize role changes across counters.
    db.session.scalar(db.select(Settings).where(Settings.id == 1).with_for_update())
    user = db.get_or_404(User, user_id) if user_id else User()
    name, email, role = (
        text(data, "name", 100),
        text(data, "email", 254).lower(),
        text(data, "role", 20),
    )
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or role not in ROLES:
        abort(400, "Enter a valid email and role.")
    active = data.get("active", True)
    if type(active) is not bool:
        abort(400, "active must be true or false.")
    if user_id == g.user.id and (not active or role != "admin"):
        abort(400, "The main administrator must remain active.")
    if role == "admin" and user_id != g.user.id:
        abort(403, "This installation has one administrator. Choose a staff role.")
    if not user_id or data.get("password"):
        user.password_hash = password_hasher.hash(validate_password(data))
    user.name, user.email, user.role, user.active = name, email, role, active
    if user_id:
        user.session_version += 1
        if user.id == g.user.id:
            from flask import session

            session["version"] = user.session_version
    db.session.add(user)
    db.session.commit()
    return jsonify(user=user.public()), 200 if user_id else 201


@admin.route("/settings", methods=["GET", "PUT"])
@roles_required("admin")
def settings():
    from flask import request

    value = db.session.get(Settings, 1)
    if request.method == "PUT":
        data = body()
        if "discount_percent" in data:
            abort(400, "Sale prices are set per product.")
        value.near_expiry_days = integer(data, "near_expiry_days", 1, 365)
        value.reorder_days = integer(data, "reorder_days", 1, 365)
        for status, field in TAX_FIELDS.items():
            key = f"{status}_tax_percent"
            if key in data:
                rate = data[key]
                setattr(value, field, None if rate in (None, "") else hundredths(rate, "Tax rate", 10_000))
        db.session.commit()
    return jsonify(
        **{f"{status}_tax_percent": display_amount(getattr(value, field))
           for status, field in TAX_FIELDS.items()},
        near_expiry_days=value.near_expiry_days,
        reorder_days=value.reorder_days,
        backup_available=callable(current_app.config.get("DESKTOP_BACKUP")),
    )


@admin.get("/backups/local")
@roles_required("admin")
def local_backup():
    dump = current_app.config.get("DESKTOP_BACKUP")
    if not callable(dump):
        abort(404)
    backup = TemporaryFile(mode="w+b")
    try:
        dump(backup)
        return send_file(backup, download_name=f"PharmacyInventory-{date.today().isoformat()}.sql",
                         as_attachment=True, mimetype="application/sql")
    except Exception:
        backup.close()
        current_app.logger.exception("Could not export the desktop database")
        abort(503, "Backup could not be completed. Try again.")
