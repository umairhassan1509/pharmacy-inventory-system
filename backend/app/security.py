from functools import wraps
from flask import abort, g, session
from .extensions import db
from .models import User

ROLES = ("admin", "pharmacist", "inventory", "manager")


def load_user():
    g.user = None
    if session.get("user_id"):
        user = db.session.get(User, session["user_id"])
        if user and user.active and user.session_version == session.get("version"):
            g.user = user
        else:
            session.clear()


def roles_required(*roles):
    def decorator(func):
        @wraps(func)
        def wrapped(*args, **kwargs):
            if not g.user:
                abort(401, "Please sign in to continue.")
            if roles and g.user.role not in roles and g.user.role != "admin":
                abort(403, "Your role does not allow this action.")
            return func(*args, **kwargs)

        return wrapped

    return decorator
