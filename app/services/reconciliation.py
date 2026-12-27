"""Read-only checks over persisted simulated transactions and SIP executions."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.money import settlement
from app.models import SIPExecution, Transaction


def reconcile(db: Session) -> list[dict[str, str]]:
    issues = []
    transactions = db.scalars(select(Transaction)).all()
    executions = db.scalars(select(SIPExecution)).all()
    seen_keys = set()
    seen_occurrences = set()
    tx_ids = {tx.id for tx in transactions}
    for tx in transactions:
        key = (tx.user_id, tx.source, tx.idempotency_key)
        if key in seen_keys:
            issues.append({"code": "DUPLICATE_OPERATION", "id": tx.id})
        seen_keys.add(key)
        if tx.amount_paise <= 0 or tx.price_paise <= 0 or tx.units <= 0:
            issues.append({"code": "INVALID_TRANSACTION", "id": tx.id})
            continue
        units, residual = settlement(tx.amount_paise, Decimal(tx.price_paise) / 100)
        if (tx.units, tx.residual) != (units, residual):
            issues.append({"code": "LEDGER_MISMATCH", "id": tx.id})
    for execution in executions:
        key = (execution.sip_id, execution.scheduled_for)
        if key in seen_occurrences:
            issues.append({"code": "DUPLICATE_OCCURRENCE", "id": execution.id})
        seen_occurrences.add(key)
        if execution.status == "completed" and execution.transaction_id not in tx_ids:
            issues.append({"code": "MISSING_CONFIRMATION", "id": execution.id})
    return issues
