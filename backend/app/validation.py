from datetime import date
from flask import abort, request


def body():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        abort(400, "A JSON object is required.")
    return value


def text(data, key, maximum=120):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        abort(400, f"{key} is required and must be at most {maximum} characters.")
    return value.strip()


def integer(data, key, minimum=0, maximum=100000000):
    value = data.get(key)
    if type(value) is not int or not minimum <= value <= maximum:
        abort(400, f"{key} must be an integer between {minimum} and {maximum}.")
    return value


def day(data, key):
    try:
        return date.fromisoformat(data[key])
    except (KeyError, TypeError, ValueError):
        abort(400, f"{key} must be a valid ISO date.")


def request_key(data):
    return text(data, "request_key", 64)
