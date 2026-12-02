"""#4: explicit linear model-unit conversion, outside the production manifest."""
from decimal import Decimal

MM_PER_UNIT = {"mm": Decimal("1"), "m": Decimal("1000"),
               "in": Decimal("25.4"), "ft": Decimal("304.8")}


def convert(value, source, target):
    if source not in MM_PER_UNIT or target not in MM_PER_UNIT:
        raise ValueError("Expected mm, m, in or ft")
    length = Decimal(str(value))
    if not length.is_finite():
        raise ValueError("Length must be finite")
    return length * MM_PER_UNIT[source] / MM_PER_UNIT[target]
