from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from app.models import Transaction
from app.services.purchases import purchase


def test_purchase_idempotency_and_ledger(env):
    client, factory, clock, price = env
    body = {"amount_inr": "333.33", "idempotency_key": "one"}
    first = client.post("/api/v1/purchases", json=body)
    assert first.status_code == 201, first.text
    assert first.json()["gold_grams"] == "0.0444"
    assert first.json()["rounding_residual_inr"] == "0.330000"
    assert client.post("/api/v1/purchases", json=body).json() == first.json()
    assert client.post("/api/v1/purchases", json={**body, "amount_inr": "500"}).status_code == 409
    second = client.post("/api/v1/purchases", json={**body, "idempotency_key": "two"})
    assert (
        second.status_code == 201
        and second.json()["transaction_id"] != first.json()["transaction_id"]
    )
    assert len(client.get("/api/v1/users/alice/ledger").json()) == 2
    assert client.get("/api/v1/users/bob/ledger").status_code == 403
    assert (
        client.get(
            f"/api/v1/purchases/{first.json()['transaction_id']}", headers={"X-User-ID": "bob"}
        ).status_code
        == 404
    )


def test_quote_confirmation_and_expiry(env):
    client, _, clock, _ = env
    q = client.post(
        "/api/v1/chat", json={"message": "Buy gold worth 500", "request_id": "chat1"}
    ).json()
    assert q["requires_confirmation"] and q["action"]["status"] == "pending"
    replay = client.post(
        "/api/v1/chat", json={"message": "Buy gold worth 500", "request_id": "chat1"}
    ).json()
    assert replay["action"]["quote_id"] == q["action"]["quote_id"]
    assert client.get("/api/v1/users/alice/ledger").json() == []
    confirmed = client.post(
        "/api/v1/chat", json={"message": "Confirm", "request_id": "chat2"}
    ).json()
    assert confirmed["action"]["status"] == "completed"
    assert len(client.get("/api/v1/users/alice/ledger").json()) == 1
    client.post("/api/v1/chat", json={"message": "Buy gold worth 500", "request_id": "chat3"})
    clock.instant = clock.instant.replace(hour=13)
    expired = client.post("/api/v1/chat", json={"message": "Confirm", "request_id": "chat4"}).json()
    assert "expired" in expired["message"]
    assert len(client.get("/api/v1/users/alice/ledger").json()) == 1


def test_concurrent_duplicate(env):
    _, factory, clock, price = env

    def run():
        with factory() as db:
            return purchase(db, "alice", "500", "same", price, clock).id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _: run(), range(2)))
    assert ids[0] == ids[1]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 1
