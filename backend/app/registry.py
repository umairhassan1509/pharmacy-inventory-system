"""Search the bundled historical Pakistan registration snapshot."""

import csv
from functools import lru_cache
import gzip
from pathlib import Path

from flask import Blueprint, abort, jsonify, request

from .security import roles_required

registry = Blueprint("registry", __name__, url_prefix="/api")
DATA_FILE = Path(__file__).resolve().parent / "data" / "drap-registrations.csv.gz"
PAGE_SIZE = 25


@lru_cache(maxsize=1)
def registration_records():
    with gzip.open(DATA_FILE, "rt", encoding="utf-8", newline="") as data:
        return tuple(
            (row, " ".join(row[field] for field in ("name", "registration", "holder", "composition")).casefold())
            for row in csv.DictReader(data)
        )


@registry.get("/medicine-registry")
@roles_required()
def find_registrations():
    terms = request.args.get("q", "")[:160].casefold().split()
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        abort(400, "Invalid page.")
    records = registration_records()
    if terms:
        records = [(row, search) for row, search in records if all(term in search for term in terms)]
    total = len(records)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    start = (page - 1) * PAGE_SIZE
    return jsonify(
        products=[row for row, _ in records[start:start + PAGE_SIZE]],
        page=page,
        pages=pages,
        total=total,
    )
