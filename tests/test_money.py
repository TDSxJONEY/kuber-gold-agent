from decimal import Decimal

import pytest

from app.core.money import paise, settlement


def test_exact_round_down_and_residual():
    assert paise("333.33", Decimal("10"), Decimal("100000")) == 33333
    assert settlement(33333, Decimal("7500.00")) == (444, 330000)
    assert settlement(50000, Decimal("7500.00")) == (666, 500000)


@pytest.mark.parametrize(
    "value", ["0", "-1", "0.5", "100000000000", "NaN", "Infinity", "1.234", "abc"]
)
def test_invalid_money(value):
    with pytest.raises(ValueError):
        paise(value, Decimal("10"), Decimal("100000"))


def test_trailing_zeroes_and_boundaries():
    assert paise("10.00", Decimal("10"), Decimal("100000")) == 1000
    assert paise("100000", Decimal("10"), Decimal("100000")) == 10000000


def test_invalid_price():
    for value in (Decimal("0"), Decimal("NaN"), Decimal("7500.001")):
        with pytest.raises(ValueError):
            settlement(10000, value)
