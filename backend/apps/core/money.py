from decimal import Decimal, ROUND_HALF_UP
from rest_framework.exceptions import ValidationError

TWO = Decimal("0.01")
ZERO = Decimal("0")
HUNDRED = Decimal("100")

def money(x):
    return Decimal(x).quantize(TWO, rounding=ROUND_HALF_UP)

def line_tax(amount, rate):
    return money(Decimal(amount) * Decimal(rate) / HUNDRED)

def taxed_totals(lines, discount):
    """lines: [(line_total, tax_rate_percent)]. Returns (subtotal, tax, total).

    Each line is taxed at its own rate. A discount is an amount taken off the untaxed subtotal and is
    spread over the lines in proportion to their value, so the tax is reduced the same way. Tax is
    rounded once, on the total, so a single rate gives exactly taxable * rate.
    """
    subtotal = money(sum((Decimal(a) for a, _ in lines), ZERO))
    discount = Decimal(discount or 0)
    if discount > subtotal:
        raise ValidationError({"discount": ["Discount cannot exceed the subtotal."]})
    taxable = subtotal - discount
    raw_tax = sum((Decimal(a) * Decimal(r) for a, r in lines), ZERO) / HUNDRED
    tax = money(raw_tax * taxable / subtotal) if subtotal else ZERO
    return subtotal, tax, money(taxable + tax)
