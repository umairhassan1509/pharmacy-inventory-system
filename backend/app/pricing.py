import re

from flask import abort


BUYER_DISCOUNTS = {"customer": 0, "shopkeeper": 2000}


def buyer_discount(buyer_type):
    if not isinstance(buyer_type, str) or buyer_type not in BUYER_DISCOUNTS:
        abort(400, "Choose Customer or Shopkeeper.")
    return BUYER_DISCOUNTS[buyer_type]


def hundredths(value, label, maximum):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,2})?", value):
        abort(400, f"{label} must be a non-negative decimal with up to two decimal places.")
    whole, _, fraction = value.partition(".")
    amount = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if amount > maximum:
        abort(400, f"{label} cannot exceed {display_amount(maximum)}.")
    return amount


def display_amount(amount):
    if amount is None:
        return None
    return f"{amount // 100}.{amount % 100:02d}"


def pricing_terms(price, rate):
    return {"unit_price_minor": price, "discount_bps": rate}


def sale_amounts(sale):
    return {
        "unit_price_pkr": display_amount(sale.unit_price_minor),
        "discount_percent": display_amount(sale.discount_bps),
        "discount_pkr": display_amount(sale.discount_minor),
        "total_pkr": display_amount(sale.total_minor),
    }
