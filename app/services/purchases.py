import hashlib
import json
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.core.clock import Clock
from app.core.errors import DomainError
from app.core.logging import audit
from app.core.money import grams, paise, rupees, settlement
from app.models import Quote, Transaction, User
from app.services.pricing import PriceProvider


def lock(db: Session) -> None:
    db.execute(text("BEGIN IMMEDIATE"))


def user(db: Session, user_id: str) -> None:
    if not db.get(User, user_id):
        db.add(User(id=user_id))
        db.flush()


def amount(value: str) -> int:
    try:
        return paise(value, settings.min_purchase, settings.max_purchase)
    except ValueError as exc:
        raise DomainError(str(exc)) from exc


def fingerprint(*parts: object) -> str:
    return hashlib.sha256(
        json.dumps(parts, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def receipt(tx: Transaction) -> dict:
    return {
        "transaction_id": tx.id,
        "user_id": tx.user_id,
        "amount_inr": rupees(tx.amount_paise),
        "gold_grams": grams(tx.units),
        "reference_price_inr_per_gram": rupees(tx.price_paise),
        "rounding_residual_inr": f"{Decimal(tx.residual) / 1000000:.6f}",
        "source": tx.source,
        "sip_id": tx.sip_id,
        "scheduled_for": tx.scheduled_for,
        "status": "completed",
        "created_at": tx.created_at,
    }


def quote_receipt(q: Quote) -> dict:
    return {
        "quote_id": q.id,
        "amount_inr": rupees(q.amount_paise),
        "gold_grams": grams(q.units),
        "reference_price_inr_per_gram": rupees(q.price_paise),
        "rounding_residual_inr": f"{Decimal(q.residual) / 1000000:.6f}",
        "expires_at": q.expires_at,
        "status": q.status,
    }


def create_quote(
    db: Session,
    user_id: str,
    amount_text: str,
    price: PriceProvider,
    clock: Clock,
    request_id: str | None = None,
) -> Quote:
    value = amount(amount_text)
    with db.begin():
        lock(db)
        if request_id:
            old = db.scalar(
                select(Quote).where(Quote.user_id == user_id, Quote.request_id == request_id)
            )
            if old:
                if old.amount_paise != value:
                    raise DomainError("Request ID was already used for a different quote", 409)
                audit(
                    "duplicate_request_detected",
                    user_id=user_id,
                    request_id=request_id,
                    quote_id=old.id,
                )
                return old
        current = price.get()
        units, residual = settlement(value, current)
        if units == 0:
            raise DomainError("Amount is too small at the configured reference price")
        user(db, user_id)
        q = Quote(
            user_id=user_id,
            request_id=request_id,
            amount_paise=value,
            price_paise=int(current * 100),
            units=units,
            residual=residual,
            expires_at=(clock.now() + timedelta(minutes=5)).isoformat(),
        )
        db.add(q)
    audit(
        "quote_created",
        user_id=user_id,
        request_id=request_id,
        quote_id=q.id,
        amount=amount_text,
        price=str(current),
    )
    return q


def purchase(
    db: Session,
    user_id: str,
    amount_text: str,
    key: str,
    price: PriceProvider,
    clock: Clock,
    quote_id: str | None = None,
) -> Transaction:
    value = amount(amount_text)
    fp = fingerprint(value, quote_id)
    with db.begin():
        lock(db)
        existing = db.scalar(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.source == "one_time",
                Transaction.idempotency_key == key,
            )
        )
        if existing:
            if existing.fingerprint != fp:
                raise DomainError("Idempotency key was already used for a different purchase", 409)
            audit(
                "duplicate_request_detected",
                user_id=user_id,
                transaction_id=existing.id,
                idempotency_key=key,
            )
            return existing
        user(db, user_id)
        q = None
        if quote_id:
            q = db.get(Quote, quote_id)
            if not q or q.user_id != user_id:
                raise DomainError("Quote not found", 404)
            if q.status != "pending" or q.expires_at <= clock.now().isoformat():
                raise DomainError("Quote is expired or already used", 409)
            if q.amount_paise != value:
                raise DomainError("Purchase amount differs from quote", 409)
        current = price.get()
        if q and q.price_paise != int(current * 100):
            raise DomainError("Reference price changed; request a new quote", 409)
        units, residual = settlement(value, current)
        if units == 0:
            raise DomainError("Amount is too small at the configured reference price")
        audit("purchase_authorized", user_id=user_id, idempotency_key=key, amount=amount_text)
        tx = Transaction(
            user_id=user_id,
            amount_paise=value,
            price_paise=int(current * 100),
            units=units,
            residual=residual,
            source="one_time",
            idempotency_key=key,
            fingerprint=fp,
        )
        db.add(tx)
        if q:
            q.status = "confirmed"
        db.flush()
    audit(
        "purchase_completed",
        user_id=user_id,
        transaction_id=tx.id,
        idempotency_key=key,
        amount=amount_text,
        price=str(current),
        gold_quantity=grams(tx.units),
        status="completed",
    )
    return tx
