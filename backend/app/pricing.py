import re

from flask import abort


BUYER_PRICE_FIELDS = {"customer": "unit_price_minor", "shopkeeper": "wholesale_price_minor"}
TAX_FIELDS = {"filer": "filer_tax_bps", "non_filer": "non_filer_tax_bps"}

# FBR withholding income tax rate card, Tax Year 2027, p. 17.
# These are transaction classifications, not product or retail-customer defaults.
FBR_SCHEMES = {
    "236h": {"label": "236H · Sale to a retailer", "rates": {"filer": 50, "non_filer": 250}},
    "236g": {"label": "236G · Sale to a distributor, dealer or wholesaler (non-fertilizer)",
             "rates": {"filer": 10, "non_filer": 200}},
}


def tax_scheme(data, buyer_type, status):
    scheme = data.get("tax_scheme", "configured")
    if scheme == "configured":
        return scheme
    if not isinstance(scheme, str) or scheme not in FBR_SCHEMES:
        abort(400, "Choose a supported income tax classification.")
    if buyer_type != "shopkeeper" or status == "not_checked":
        abort(400, "FBR business-sale rates require a shopkeeper sale and a verified ATL status.")
    return scheme


def fbr_tax_rate(data, status, scheme):
    rate = FBR_SCHEMES[scheme]["rates"][status]
    if data["expected_tax_bps"] != rate:
        abort(409, "The tax rate changed. Reload pricing before recording the sale.")
    return rate


def validate_buyer(buyer_type):
    if not isinstance(buyer_type, str) or buyer_type not in BUYER_PRICE_FIELDS:
        abort(400, "Choose Customer or Shopkeeper.")


def buyer_price(medicine, buyer_type):
    return getattr(medicine, BUYER_PRICE_FIELDS[buyer_type])


def tax_rates(settings):
    return {status: getattr(settings, field) for status, field in TAX_FIELDS.items()}


def tax_selection(data):
    status = data.get("tax_status", "not_checked")
    if not isinstance(status, str) or status not in (*TAX_FIELDS, "not_checked"):
        abort(400, "Choose a valid income tax status.")
    quoted = data.get("expected_tax_bps")
    if status == "not_checked":
        if quoted is not None:
            abort(400, "An unchecked tax status cannot carry a tax rate.")
    elif type(quoted) is not int or not 0 <= quoted <= 10_000:
        abort(400, "Reload the applicable tax rate before recording this sale.")
    return status


def tax_rate(data, status, settings):
    rate = getattr(settings, TAX_FIELDS[status])
    if rate is None:
        abort(409, "Ask the administrator to confirm and set the applicable tax rate first.")
    if data["expected_tax_bps"] != rate:
        abort(409, "The tax rate changed. Reload pricing before recording the sale.")
    return rate


def tax_amount(net, rate):
    return None if rate is None else (net * rate + 5_000) // 10_000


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


def sale_tax_amounts(sale):
    return {
        "tax_status": sale.tax_status,
        "tax_percent": display_amount(sale.tax_bps),
        "tax_pkr": display_amount(sale.tax_minor),
        "amount_payable_pkr": display_amount(
            sale.total_minor + (sale.tax_minor or 0) if sale.total_minor is not None else None
        ),
    }
