from decimal import Decimal

from app.config import settings
from app.core.errors import DomainError
from app.core.logging import audit


class PriceProvider:
    def __init__(self, price: Decimal | None = None, unavailable: bool = False):
        self.price = price if price is not None else settings.reference_price
        self.unavailable = unavailable

    def get(self) -> Decimal:
        if self.unavailable:
            audit("price_provider_unavailable", error_code="PRICE_UNAVAILABLE")
            raise DomainError(
                "Simulated reference price is temporarily unavailable; no purchase was made", 503
            )
        if not self.price.is_finite() or self.price <= 0 or self.price.as_tuple().exponent < -2:
            raise DomainError("Invalid configured reference price", 503)
        return self.price
