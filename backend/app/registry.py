"""Search the bundled historical Pakistan registration snapshot."""

from collections import Counter
import csv
from functools import lru_cache
import gzip
from pathlib import Path

from flask import Blueprint, abort, g, jsonify, request

from .extensions import db
from .audit_identity import digest
from .security import roles_required
from .services import lookup_key, medicine_stock, product_key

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



# Use complete name and composition matches only. Each local variant still has its own stock.
def listing_identity(name, composition):
    name, composition = lookup_key(name), lookup_key(composition)
    return (name, composition) if name and composition else None


@lru_cache(maxsize=1)
def indexed_listings():
    rows = (
        (row, lookup_key(row["name"]), lookup_key(row["composition"]),
         listing_identity(row["name"], row["composition"]))
        for row, _ in registration_records()
    )
    return tuple(sorted(((row, name, generic, identity, digest(row)) for row, name, generic, identity in rows), key=lambda row: row[1]))


@lru_cache(maxsize=1)
def reference_keys():
    return {digest(row): row for row, _ in registration_records()}


@lru_cache(maxsize=1)
def listing_identity_counts():
    return Counter(identity for _, _, _, identity, _ in indexed_listings() if identity)


def term_match(query, value):
    return all(term in value for term in query.split())


def named_inventory_product(medicine):
    if not medicine.brand or lookup_key(medicine.name).startswith(lookup_key(medicine.brand) + " "):
        return medicine.name
    return f"{medicine.brand} · {medicine.name}"


def local_result(medicine, units):
    return {
        "medicine_id": medicine.id,
        "name": named_inventory_product(medicine),
        "generic_name": medicine.generic_name,
        "strength": medicine.strength,
        "barcode": medicine.barcode,
        "usable_units": int(units),
    }


@registry.get("/medicine-list")
@roles_required()
def medicine_list():
    query = lookup_key(request.args.get("q", "")[:160])
    mode = request.args.get("mode", "medicine")
    stock = request.args.get("stock", "")
    if mode not in ("medicine", "generic", "condition") or stock not in ("", "in", "out", "unrecorded"):
        abort(400, "Choose a valid medicine filter.")
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        abort(400, "Invalid page.")

    local = list(db.session.execute(medicine_stock()))
    represented = set()
    imported_keys = {medicine.reference_key for medicine, _ in local if medicine.reference_key}
    matches = []
    for medicine, units in local:
        identity = listing_identity(medicine.name, medicine.generic_name)
        if mode == "condition" and query:
            matched = query in {lookup_key(value) for value in medicine.conditions or []}
        elif mode == "generic":
            matched = term_match(query, lookup_key(medicine.generic_name))
        else:
            description = lookup_key(f"{medicine.brand or ''} {medicine.name} {medicine.strength} {medicine.barcode or ''}")
            matched = term_match(query, description)
        if identity and listing_identity_counts().get(identity) == 1 and (matched or mode != "condition"):
            represented.add(identity)
        if not matched or stock == "unrecorded" or (stock == "in" and units <= 0) or (stock == "out" and units > 0):
            continue

        row = local_result(medicine, units)
        exact_identity = query in {lookup_key(medicine.name), lookup_key(medicine.brand),
                                   lookup_key(f"{medicine.brand or ''} {medicine.name}"),
                                   lookup_key(f"{medicine.name} {medicine.strength}"),
                                   lookup_key(medicine.barcode)}
        equivalent = product_key(medicine) if query and mode == "medicine" and exact_identity and not units and g.user.role == "admin" else None
        if equivalent:
            row["alternatives"] = [
                local_result(candidate, available) for candidate, available in local
                if available > 0 and product_key(candidate) == equivalent
            ]
        matches.append(row)

    references = []
    if stock in ("", "unrecorded"):
        for row, name, generic, identity, source_key in indexed_listings():
            if identity in represented or source_key in imported_keys:
                continue
            if query and mode == "condition":
                if query not in CONDITIONS_BY_REGISTRATION.get(row["registration"], ()):
                    continue
            elif not term_match(query, generic if mode == "generic" else name):
                continue
            references.append(row)

    # Saved inventory appears before the reference-only listings.
    matches.sort(key=lambda row: (lookup_key(row["name"]), row["medicine_id"]))
    page_size = 10
    total = len(matches) + len(references)
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    start = (page - 1) * page_size
    result = matches[start:start + page_size]
    reference_start = max(0, start - len(matches))
    result.extend({
        "medicine_id": None,
        "name": row["name"],
        "generic_name": row["composition"],
        "usable_units": 0,
        "reference": {**row, "reference_key": digest(row)},
    } for row in references[reference_start:reference_start + page_size - len(result)])
    return jsonify(medicines=result, page=page, pages=pages, page_size=page_size, total=total)
