from argon2.exceptions import VerificationError, InvalidHashError
from flask import Blueprint, abort, g, jsonify, session
from flask_wtf.csrf import generate_csrf
from .extensions import db, limiter, password_hasher
from .models import User
from .security import roles_required
from .validation import body, text

auth = Blueprint("auth", __name__, url_prefix="/api/auth")
# A dummy verification keeps unknown-account failures on the same hashing path.
DUMMY_HASH = password_hasher.hash("unused dummy authentication secret")


@auth.get("/session")
def current_session():
    return jsonify(user=g.user.public() if g.user else None, csrf_token=generate_csrf())


@auth.post("/login")
@limiter.limit("5 per minute")
def login():
    data = body()
    email = text(data, "email", 254).lower()
    password = data.get("password")
    if not isinstance(password, str) or not 1 <= len(password) <= 128:
        abort(401, "Email or password is incorrect.")
    user = db.session.scalar(db.select(User).where(User.email == email))
    try:
        password_hasher.verify(user.password_hash if user else DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        abort(401, "Email or password is incorrect.")
    if not user or not user.active:
        abort(401, "Email or password is incorrect.")
    if password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = password_hasher.hash(password)
        db.session.commit()
    session.clear()
    session.permanent = True
    session.update(user_id=user.id, version=user.session_version)
    return jsonify(user=user.public(), csrf_token=generate_csrf())


@auth.post("/logout")
@roles_required()
def logout():
    # Invalidate existing copies of this user's session cookie as well.
    g.user.session_version += 1
    db.session.commit()
    session.clear()
    return jsonify(message="Signed out.", csrf_token=generate_csrf())
