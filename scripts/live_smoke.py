"""Start a real local Uvicorn process, probe it, and stop it."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as directory:
        environment = os.environ.copy()
        environment["DATABASE_URL"] = f"sqlite:///{Path(directory) / 'live.db'}"
        environment["SCHEDULER_ENABLED"] = "false"
        kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ],
            cwd=root,
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **kwargs,
        )
        try:
            with httpx.Client(base_url="http://127.0.0.1:8000", timeout=2) as client:
                for _ in range(30):
                    try:
                        if client.get("/health").status_code == 200:
                            break
                    except httpx.ConnectError:
                        time.sleep(0.2)
                else:
                    raise RuntimeError("Server did not become healthy")
                assert client.get("/ready").json()["status"] == "ready"
                assert client.get("/docs").status_code == 200
                assert client.get("/openapi.json").json()["openapi"].startswith("3.")
                headers = {"X-User-ID": "live-demo"}
                question = client.post(
                    "/api/v1/chat",
                    headers=headers,
                    json={"message": "Is gold a good investment?", "request_id": "smoke-q"},
                )
                assert (
                    question.status_code == 200 and question.json()["intent"] == "GOLD_INFORMATION"
                )
                body = {"amount_inr": "333.33", "idempotency_key": "smoke-buy"}
                first = client.post("/api/v1/purchases", headers=headers, json=body)
                retry = client.post("/api/v1/purchases", headers=headers, json=body)
                assert first.status_code == 201 and first.json() == retry.json()
                assert (
                    len(client.get("/api/v1/users/live-demo/ledger", headers=headers).json()) == 1
                )
                print("PASS: live Uvicorn health, ready, docs, OpenAPI, chat, purchase and retry")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            # Windows may release SQLite's file handle shortly after process exit.
            time.sleep(1)


if __name__ == "__main__":
    main()
