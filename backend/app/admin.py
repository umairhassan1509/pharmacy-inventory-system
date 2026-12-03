import re
from flask import Blueprint, abort, g, jsonify
from .extensions import db, password_hasher
from .models import Settings, User
from .pricing import display_amount, hundredths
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
    # Serialize admin account changes to protect the last active administrator.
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
        abort(400, "Use another administrator to change your own access.")
    if (
        user_id
        and user.role == "admin"
        and user.active
        and (role != "admin" or not active)
    ):
        other_admin = db.session.scalar(
            db.select(User).where(
                User.role == "admin", User.active.is_(True), User.id != user_id
            )
        )
        if not other_admin:
            abort(400, "At least one active administrator is required.")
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
        value.near_expiry_days = integer(data, "near_expiry_days", 1, 365)
        value.reorder_days = integer(data, "reorder_days", 1, 365)
        if "discount_percent" in data:
            value.discount_bps = hundredths(data["discount_percent"], "Discount", 10_000)
        db.session.commit()
    return jsonify(
        near_expiry_days=value.near_expiry_days,
        reorder_days=value.reorder_days,
        discount_percent=display_amount(value.discount_bps),
    )
