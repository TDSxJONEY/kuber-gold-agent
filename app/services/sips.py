import calendar
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.errors import DomainError
from app.core.logging import audit
from app.core.money import grams, rupees, settlement
from app.models import SIP, SIPExecution, Transaction
from app.services.pricing import PriceProvider
from app.services.purchases import amount, fingerprint, lock, user


def next_date(current: date, frequency: str, anchor: int) -> date:
    if frequency == "daily":
        return current + timedelta(days=1)
    if frequency == "weekly":
        return current + timedelta(days=7)
    month = current.month + 1
    year = current.year + (month > 12)
    month = (month - 1) % 12 + 1
    return date(year, month, min(anchor, calendar.monthrange(year, month)[1]))


def sip_receipt(sip: SIP) -> dict:
    return {
        "sip_id": sip.id,
        "user_id": sip.user_id,
        "amount_inr": rupees(sip.amount_paise),
        "frequency": sip.frequency,
        "status": sip.status,
        "start_date": sip.start_date,
        "anchor_day": sip.anchor_day,
        "next_execution_date": sip.next_date,
    }


def create_sip(
    db: Session,
    user_id: str,
    amount_text: str,
    frequency: str,
    start_date: date,
    key: str,
    clock: Clock,
    anchor_day: int | None = None,
) -> SIP:
    value = amount(amount_text)
    if frequency not in {"daily", "weekly", "monthly"}:
        raise DomainError("Frequency must be daily, weekly or monthly")
    if anchor_day is None:
        anchor_day = start_date.day
    if anchor_day < 1 or anchor_day > 31:
        raise DomainError("Anchor day must be 1 to 31")
    fp = fingerprint(value, frequency, start_date.isoformat(), anchor_day)
    with db.begin():
        lock(db)
        old = db.scalar(select(SIP).where(SIP.user_id == user_id, SIP.idempotency_key == key))
        if old:
            if old.fingerprint != fp:
                raise DomainError("Idempotency key was already used for a different SIP", 409)
            audit("duplicate_request_detected", user_id=user_id, sip_id=old.id, idempotency_key=key)
            return old
        if start_date < clock.business_date():
            raise DomainError("Start date cannot be in the past")
        user(db, user_id)
        sip = SIP(
            user_id=user_id,
            amount_paise=value,
            frequency=frequency,
            start_date=start_date.isoformat(),
            anchor_day=anchor_day,
            next_date=start_date.isoformat(),
            idempotency_key=key,
            fingerprint=fp,
        )
        db.add(sip)
        db.flush()
    audit("sip_created", user_id=user_id, sip_id=sip.id, amount=amount_text, status="active")
    return sip


def change_status(db: Session, sip_id: str, user_id: str, action: str, clock: Clock) -> SIP:
    with db.begin():
        lock(db)
        sip = db.get(SIP, sip_id)
        if not sip or sip.user_id != user_id:
            raise DomainError("SIP not found", 404)
        allowed = {
            "pause": ("active", "paused"),
            "resume": ("paused", "active"),
            "cancel": ("active", "cancelled"),
        }
        if action == "cancel" and sip.status == "paused":
            pass
        elif action not in allowed or sip.status != allowed[action][0]:
            raise DomainError("Invalid SIP state transition", 409)
        sip.status = allowed[action][1]
        if action == "resume":
            while sip.next_date < clock.business_date().isoformat():
                sip.next_date = next_date(
                    date.fromisoformat(sip.next_date), sip.frequency, sip.anchor_day
                ).isoformat()
        sip.updated_at = clock.now().isoformat()
    audit(
        {"pause": "sip_paused", "resume": "sip_resumed", "cancel": "sip_cancelled"}[action],
        user_id=user_id,
        sip_id=sip.id,
        status=sip.status,
    )
    return sip


def execute_due(db: Session, price: PriceProvider, clock: Clock, limit: int = 20) -> list[dict]:
    results = []
    for _ in range(limit):
        with db.begin():
            lock(db)
            sip = db.scalar(
                select(SIP)
                .where(SIP.status == "active", SIP.next_date <= clock.business_date().isoformat())
                .order_by(SIP.next_date, SIP.id)
                .limit(1)
            )
            if not sip:
                break
            occurrence = sip.next_date
            execution = db.scalar(
                select(SIPExecution).where(
                    SIPExecution.sip_id == sip.id, SIPExecution.scheduled_for == occurrence
                )
            )
            if execution and execution.status == "completed":
                sip.next_date = next_date(
                    date.fromisoformat(occurrence), sip.frequency, sip.anchor_day
                ).isoformat()
                continue
            if not execution:
                execution = SIPExecution(
                    sip_id=sip.id, scheduled_for=occurrence, status="pending", attempts=0
                )
                db.add(execution)
            execution.attempts += 1
            db.flush()
            audit(
                "sip_occurrence_started",
                user_id=sip.user_id,
                sip_id=sip.id,
                occurrence_id=execution.id,
                scheduled_for=occurrence,
            )
            try:
                current_price = price.get()
                units, residual = settlement(sip.amount_paise, current_price)
                if units == 0:
                    raise DomainError("Amount is too small at the configured reference price", 503)
                tx = Transaction(
                    user_id=sip.user_id,
                    amount_paise=sip.amount_paise,
                    price_paise=int(current_price * 100),
                    units=units,
                    residual=residual,
                    source="sip",
                    idempotency_key=f"{sip.id}:{occurrence}",
                    fingerprint=fingerprint(sip.id, occurrence),
                    sip_id=sip.id,
                    scheduled_for=occurrence,
                )
                db.add(tx)
                db.flush()
                execution.transaction_id = tx.id
                execution.status = "completed"
                execution.last_error = None
                sip.next_date = next_date(
                    date.fromisoformat(occurrence), sip.frequency, sip.anchor_day
                ).isoformat()
                result = {
                    "sip_id": sip.id,
                    "scheduled_for": occurrence,
                    "transaction_id": tx.id,
                    "gold_grams": grams(units),
                    "status": "completed",
                }
                event = (
                    "sip_occurrence_completed",
                    {
                        "user_id": sip.user_id,
                        "sip_id": sip.id,
                        "occurrence_id": execution.id,
                        "transaction_id": tx.id,
                        "status": "completed",
                    },
                )
            except DomainError as exc:
                execution.status = "failed"
                execution.last_error = exc.message
                result = {"sip_id": sip.id, "scheduled_for": occurrence, "status": "failed"}
                event = (
                    "sip_occurrence_failed",
                    {
                        "user_id": sip.user_id,
                        "sip_id": sip.id,
                        "occurrence_id": execution.id,
                        "error_code": "PRICE_UNAVAILABLE",
                        "status": "failed",
                    },
                )
        results.append(result)
        audit(event[0], **event[1])
        if result["status"] == "failed":
            break
    return results
