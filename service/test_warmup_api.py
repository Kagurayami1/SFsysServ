from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from service import main as local_main


class FakeWarmupManager:
    def __init__(self) -> None:
        self.status = "idle"
        self.keepalive_enabled = False
        self.interval_seconds = 1200
        self.last_warmup_at: str | None = None
        self.last_keepalive_at: str | None = None
        self.last_error: str | None = None

    def get_status(self) -> local_main.WarmupStatusResponse:
        return local_main.WarmupStatusResponse(
            status=self.status,  # type: ignore[arg-type]
            keepaliveEnabled=self.keepalive_enabled,
            intervalSeconds=self.interval_seconds,
            lastWarmupAt=self.last_warmup_at,
            lastKeepaliveAt=self.last_keepalive_at,
            lastError=self.last_error,
        )

    def configure(self, keepalive_enabled: bool, interval_seconds: int) -> local_main.WarmupStatusResponse:
        self.keepalive_enabled = keepalive_enabled
        self.interval_seconds = interval_seconds
        return self.get_status()

    def run_async(self) -> bool:
        if self.status == "warming":
            return False
        self.status = "warming"
        self.last_error = None
        return True


def run_tests() -> None:
    with TestClient(local_main.app) as client:
        # 1) /warmup/config boundary
        r_low = client.post("/warmup/config", json={"keepaliveEnabled": True, "intervalSeconds": 299})
        assert r_low.status_code == 422, r_low.text

        r_high = client.post("/warmup/config", json={"keepaliveEnabled": True, "intervalSeconds": 3601})
        assert r_high.status_code == 422, r_high.text

        # 2) /warmup/status fields + flow + /warmup/run idempotent
        original_manager = local_main.warmup_manager
        fake_manager = FakeWarmupManager()
        local_main.warmup_manager = fake_manager
        try:
            r_status = client.get("/warmup/status")
            assert r_status.status_code == 200, r_status.text
            body = r_status.json()
            for key in (
                "status",
                "keepaliveEnabled",
                "intervalSeconds",
                "lastWarmupAt",
                "lastKeepaliveAt",
                "lastError",
            ):
                assert key in body, body
            assert body["status"] == "idle", body

            r_config = client.post(
                "/warmup/config",
                json={"keepaliveEnabled": True, "intervalSeconds": 1200},
            )
            assert r_config.status_code == 200, r_config.text
            assert r_config.json()["keepaliveEnabled"] is True
            assert r_config.json()["intervalSeconds"] == 1200

            r_run_first = client.post("/warmup/run")
            assert r_run_first.status_code == 200, r_run_first.text
            first_payload = r_run_first.json()
            assert first_payload["started"] is True, first_payload
            assert first_payload["status"] == "warming", first_payload

            r_run_second = client.post("/warmup/run")
            assert r_run_second.status_code == 200, r_run_second.text
            second_payload = r_run_second.json()
            assert second_payload["started"] is False, second_payload
            assert second_payload["status"] == "warming", second_payload

            fake_manager.status = "ready"
            fake_manager.last_warmup_at = "2026-04-14T13:40:00"
            r_ready = client.get("/warmup/status")
            assert r_ready.status_code == 200, r_ready.text
            ready_payload = r_ready.json()
            assert ready_payload["status"] == "ready", ready_payload
            assert ready_payload["lastWarmupAt"] == "2026-04-14T13:40:00", ready_payload
        finally:
            local_main.warmup_manager = original_manager

    print("warmup api tests passed")


if __name__ == "__main__":
    run_tests()
