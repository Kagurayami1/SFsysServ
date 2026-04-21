from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

import gateway.main as gateway


def make_temp_file(name: str, data: bytes) -> Path:
    path = Path(tempfile.gettempdir()) / name
    path.write_bytes(data)
    return path


def main() -> None:
    original_limit = gateway.INTAKE_RATE_LIMIT_SECONDS
    gateway.INTAKE_RATE_LIMIT_SECONDS = 0

    try:
        with TestClient(gateway.app) as client:
            token = client.post("/login", json={"username": "admin1", "password": "admin123"}).json()["accessToken"]
            headers = {"Authorization": f"Bearer {token}"}

            # none provided -> 422
            r_none = client.post(
                "/intake",
                headers=headers,
                data={
                    "requestId": "req_contract_none",
                    "intakeType": "inventory_intake",
                    "currentTime": "2026-04-13T20:00:00+08:00",
                },
            )

            # both text and audio -> 422
            wav = make_temp_file("contract_both.wav", b"RIFF----WAVEfmt ")
            with wav.open("rb") as f:
                r_both = client.post(
                    "/intake",
                    headers=headers,
                    data={
                        "requestId": "req_contract_both",
                        "intakeType": "inventory_intake",
                        "currentTime": "2026-04-13T20:00:00+08:00",
                        "text": "abc",
                    },
                    files={"audio": ("contract_both.wav", f, "audio/wav")},
                )
            wav.unlink(missing_ok=True)

            # bad extension -> 415
            txt = make_temp_file("contract_bad.txt", b"bad")
            with txt.open("rb") as f:
                r_bad = client.post(
                    "/intake",
                    headers=headers,
                    data={
                        "requestId": "req_contract_bad",
                        "intakeType": "inventory_intake",
                        "currentTime": "2026-04-13T20:00:00+08:00",
                    },
                    files={"audio": ("contract_bad.txt", f, "text/plain")},
                )
            txt.unlink(missing_ok=True)

            # worker audio endpoint auth
            auth_audio = make_temp_file("contract_auth.wav", b"RIFF----WAVEfmt ")
            gateway.pending_audio_files["req_contract_auth"] = auth_audio
            r_audio_no_key = client.get("/worker/audio/req_contract_auth")
            r_audio_bad_key = client.get("/worker/audio/req_contract_auth", headers={"x-worker-key": "wrong"})
            r_audio_ok = client.get("/worker/audio/req_contract_auth", headers={"x-worker-key": "worker-dev-key"})
            gateway.pending_audio_files.pop("req_contract_auth", None)
            auth_audio.unlink(missing_ok=True)

            print("none=", r_none.status_code)
            print("both=", r_both.status_code)
            print("bad_ext=", r_bad.status_code)
            print("audio_no_key=", r_audio_no_key.status_code)
            print("audio_bad_key=", r_audio_bad_key.status_code)
            print("audio_ok_key=", r_audio_ok.status_code)
    finally:
        gateway.INTAKE_RATE_LIMIT_SECONDS = original_limit


if __name__ == "__main__":
    main()
