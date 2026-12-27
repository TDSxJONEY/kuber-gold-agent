from datetime import date, datetime, timezone

from sqlalchemy import func, select

from app.models import SIPExecution, Transaction
from app.services.sips import execute_due, next_date


def test_month_anchor():
    assert next_date(date(2028, 1, 31), "monthly", 31) == date(2028, 2, 29)
    assert next_date(date(2028, 2, 29), "monthly", 31) == date(2028, 3, 31)
    assert next_date(date(2027, 1, 31), "monthly", 31) == date(2027, 2, 28)
    assert next_date(date(2028, 1, 1), "weekly", 1) == date(2028, 1, 8)
    assert next_date(date(2028, 1, 1), "daily", 1) == date(2028, 1, 2)


def test_three_occurrences_failure_recovery_and_states(env):
    client, factory, clock, price = env
    body = {
        "amount_inr": "500",
        "frequency": "monthly",
        "start_date": "2028-01-31",
        "idempotency_key": "sip-one",
    }
    sip = client.post("/api/v1/sips", json=body)
    assert sip.status_code == 201, sip.text
    sip_id = sip.json()["sip_id"]
    assert client.post("/api/v1/sips", json=body).json()["sip_id"] == sip_id
    assert client.post("/api/v1/sips", json={**body, "amount_inr": "600"}).status_code == 409
    clock.instant = datetime(2028, 1, 31, 12, tzinfo=timezone.utc)
    price.unavailable = True
    with factory() as db:
        assert execute_due(db, price, clock)[0]["status"] == "failed"
    assert client.get("/api/v1/users/alice/ledger").json() == []
    price.unavailable = False
    for month, day in [(1, 31), (2, 29), (3, 31)]:
        clock.instant = datetime(2028, month, day, 12, tzinfo=timezone.utc)
        with factory() as db:
            assert len(execute_due(db, price, clock)) == 1
        with factory() as db:
            assert execute_due(db, price, clock) == []
    assert client.post("/api/v1/sips", json=body).json()["sip_id"] == sip_id
    assert len(client.get("/api/v1/users/alice/ledger").json()) == 3
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(SIPExecution)) == 3
        assert db.scalar(select(func.count()).select_from(Transaction)) == 3
    assert client.post(f"/api/v1/sips/{sip_id}/pause").json()["status"] == "paused"
    assert client.post(f"/api/v1/sips/{sip_id}/resume").json()["status"] == "active"
    assert client.post(f"/api/v1/sips/{sip_id}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/v1/sips/{sip_id}/resume").status_code == 409
    assert client.get(f"/api/v1/sips/{sip_id}", headers={"X-User-ID": "bob"}).status_code == 404
