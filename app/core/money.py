from decimal import Decimal, InvalidOperation, ROUND_DOWN


def decimal_text(value: str) -> Decimal:
    if not isinstance(value, str) or len(value) > 30:
        raise ValueError("Expected a short decimal string")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal") from exc
    if not result.is_finite():
        raise ValueError("Non-finite decimal")
    return result


def paise(value: str, minimum: Decimal, maximum: Decimal) -> int:
    amount = decimal_text(value)
    if amount < minimum or amount > maximum or amount.as_tuple().exponent < -2:
        raise ValueError(
            f"Amount must be INR {minimum:.2f} to {maximum:.2f} with at most 2 decimals"
        )
    return int(amount * 100)


def settlement(amount_paise: int, price: Decimal) -> tuple[int, int]:
    if amount_paise <= 0 or not price.is_finite() or price <= 0:
        raise ValueError("Invalid amount or price")
    price_paise = int(price * 100)
    if Decimal(price_paise) != price * 100:
        raise ValueError("Price must have at most two decimals")
    units = int(
        (Decimal(amount_paise * 10000) / price_paise).to_integral_value(rounding=ROUND_DOWN)
    )
    # Residual is exact in 1/10000 paise; it remains explicit in every receipt.
    return units, amount_paise * 10000 - units * price_paise


def rupees(value: int) -> str:
    return f"{Decimal(value) / 100:.2f}"


def grams(value: int) -> str:
    return f"{Decimal(value) / 10000:.4f}"
