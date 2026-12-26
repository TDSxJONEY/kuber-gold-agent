"""Isolated, repeatable HTTP and service walkthrough: python scripts/verify.py."""

import logging
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.core.clock import FixedClock  # noqa: E402
from app.database import Base, make_engine  # noqa: E402
from app.main import app, get_clock, get_db, get_price  # noqa: E402
from app.services.pricing import PriceProvider  # noqa: E402
from app.services.sips import execute_due  # noqa: E402


def main():
    with tempfile.TemporaryDirectory() as directory:
        engine = make_engine(f"sqlite:///{Path(directory) / 'demo.db'}")
        Base.metadata.create_all(engine)
        factory = sessionmaker(engine, expire_on_commit=False)
        clock = FixedClock(datetime(2028, 1, 30, 12, tzinfo=timezone.utc))
        price = PriceProvider()
        events = []

        class Collector(logging.Handler):
            def emit(self, record):
                events.append(record.getMessage())

        collector = Collector()
        logging.getLogger("kuber").addHandler(collector)

        def db_dep():
            with factory() as db:
                yield db

        app.dependency_overrides[get_db] = db_dep
        app.dependency_overrides[get_clock] = lambda: clock
        app.dependency_overrides[get_price] = lambda: price
        try:
            client = TestClient(app, headers={"X-User-ID": "walkthrough"})
            assert client.get("/health").json()["status"] == "ok"
            assert client.get("/ready").json()["status"] == "ready"
            question = client.post(
                "/api/v1/chat",
                json={"message": "Is gold a good investment?", "request_id": "demo-q"},
            ).json()
            assert question["intent"] == "GOLD_INFORMATION"
            quote = client.post(
                "/api/v1/chat",
                json={"message": "Buy gold worth 333.33", "request_id": "demo-quote"},
            ).json()
            assert quote["requires_confirmation"]
            receipt = client.post(
                "/api/v1/chat", json={"message": "Confirm", "request_id": "demo-confirm"}
            ).json()["action"]
            assert receipt["gold_grams"] == "0.0444"
            replay = client.post(
                "/api/v1/chat", json={"message": "Confirm", "request_id": "demo-confirm"}
            ).json()["action"]
            assert replay["transaction_id"] == receipt["transaction_id"]
            assert len(client.get("/api/v1/users/walkthrough/ledger").json()) == 1
            sip = client.post(
                "/api/v1/sips",
                json={
                    "amount_inr": "500",
                    "frequency": "monthly",
                    "start_date": "2028-01-31",
                    "idempotency_key": "demo-sip",
                },
            ).json()
            assert sip["status"] == "active"
            for month, day in [(1, 31), (2, 29), (3, 31)]:
                clock.instant = datetime(2028, month, day, 12, tzinfo=timezone.utc)
                with factory() as db:
                    assert len(execute_due(db, price, clock)) == 1
                with factory() as db:
                    assert execute_due(db, price, clock) == []
            assert len(client.get("/api/v1/users/walkthrough/ledger").json()) == 4
            sid = sip["sip_id"]
            assert client.post(f"/api/v1/sips/{sid}/pause").json()["status"] == "paused"
            assert client.post(f"/api/v1/sips/{sid}/resume").json()["status"] == "active"
            assert client.post(f"/api/v1/sips/{sid}/cancel").json()["status"] == "cancelled"
            price.unavailable = True
            failed = client.post(
                "/api/v1/purchases", json={"amount_inr": "500", "idempotency_key": "price-down"}
            )
            assert failed.status_code == 503
            assert len(client.get("/api/v1/users/walkthrough/ledger").json()) == 4
            print(
                "PASS: health, chat, confirmation, idempotency, three SIP instalments, lifecycle, pricing failure"
            )
            print("Correlated audit events for walkthrough:")
            for event in events:
                if '"user_id": "walkthrough"' in event:
                    print(event)
        finally:
            app.dependency_overrides.clear()
            logging.getLogger("kuber").removeHandler(collector)
            engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise
