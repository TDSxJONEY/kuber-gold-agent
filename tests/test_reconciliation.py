from app.models import SIPExecution, Transaction
from app.services.purchases import purchase
from app.services.reconciliation import reconcile
from app.services.sips import create_sip


def test_reconciliation_detects_mismatch_and_missing_confirmation(env):
    _, factory, clock, price = env
    with factory() as db:
        tx = purchase(db, "alice", "500", "reconcile", price, clock)
        sip = create_sip(db, "alice", "500", "daily", clock.business_date(), "sip-reconcile", clock)
    with factory() as db:
        assert reconcile(db) == []
        db.rollback()
        with db.begin():
            db.get(Transaction, tx.id).units += 1
            db.add(
                SIPExecution(
                    sip_id=sip.id,
                    scheduled_for="2028-01-30",
                    status="completed",
                    transaction_id=None,
                    attempts=1,
                )
            )
    with factory() as db:
        issues = reconcile(db)
    assert {issue["code"] for issue in issues} == {"LEDGER_MISMATCH", "MISSING_CONFIRMATION"}
