"""Search the bundled historical Pakistan registration snapshot."""

import csv
from functools import lru_cache
import gzip
from pathlib import Path

from flask import Blueprint, abort, jsonify, request

from .security import roles_required

registry = Blueprint("registry", __name__, url_prefix="/api")
# Brand and indication checked against the local manufacturer's Panadol label.
CONDITIONS_BY_REGISTRATION = {
    "101138": ("fever", "bukhar", "headache", "sar dard", "migraine", "toothache", "dental pain", "sore throat"),
    "101141": ("fever", "bukhar", "headache", "sar dard", "migraine", "toothache", "dental pain", "sore throat"),
    "097070": ("fever", "bukhar", "muscle pain", "joint pain", "back pain", "toothache", "dental pain"),
    "108631": ("fever", "bukhar"),
}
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
    mode = request.args.get("mode", "all")
    if mode not in ("medicine", "generic", "condition", "all"):
        abort(400, "Choose medicine name, generic name, or disease name.")
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        abort(400, "Invalid page.")
    records = registration_records()
    if mode == "condition":
        condition = " ".join(terms)
        records = [
            (row, search) for row, search in records
            if condition in CONDITIONS_BY_REGISTRATION.get(row["registration"], ())
        ]
    elif terms:
        field = {"medicine": "name", "generic": "composition"}.get(mode)
        records = [
            (row, search) for row, search in records
            if all(term in (row[field].casefold() if field else search) for term in terms)
        ]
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
