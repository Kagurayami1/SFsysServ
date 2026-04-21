from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import requests


def wait_http_ok(url: str, timeout_seconds: int = 60) -> None:
    deadline = time.time() + timeout_seconds
    last_error = ""
    while time.time() < deadline:
        try:
            response = requests.get(url, timeout=3)
            if response.status_code == 200:
                return
            last_error = f"status={response.status_code}"
        except Exception as exc:
            last_error = str(exc)
        time.sleep(1)
    raise RuntimeError(f"Timeout waiting for {url}: {last_error}")


def wait_worker_online(gateway_health_url: str, timeout_seconds: int = 60) -> None:
    deadline = time.time() + timeout_seconds
    last_payload = None
    while time.time() < deadline:
        response = requests.get(gateway_health_url, timeout=3)
        if response.status_code == 200:
            payload = response.json()
            last_payload = payload
            if payload.get("workerOnline"):
                return
        time.sleep(1)
    raise RuntimeError(f"Worker did not become online in time. last={last_payload}")


def start_process(args: list[str], env: dict[str, str], cwd: Path) -> subprocess.Popen:
    return subprocess.Popen(
        args,
        cwd=str(cwd),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def terminate_process(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> None:
    parser = argparse.ArgumentParser(description="End-to-end audio test: phone(sim) -> VPS -> worker -> local ASR+parse.")
    parser.add_argument(
        "--audio-path",
        default=r"C:\Users\kagur\Desktop\DataMining\wavtest.wav",
        help="Local audio file path to upload to gateway.",
    )
    args = parser.parse_args()

    audio_path = Path(args.audio_path)
    if not audio_path.exists() or not audio_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    repo_root = Path(__file__).resolve().parents[1]
    upload_dir = repo_root / "service" / "gateway" / "uploads_runtime"
    upload_dir.mkdir(parents=True, exist_ok=True)

    python_bin = sys.executable
    base_env = os.environ.copy()
    base_env["GATEWAY_WORKER_KEY"] = "worker-dev-key"
    base_env["GATEWAY_PUBLIC_BASE_URL"] = "http://127.0.0.1:9000"
    base_env["GATEWAY_UPLOAD_DIR"] = str(upload_dir)
    base_env["WORKER_KEY"] = "worker-dev-key"
    base_env["WORKER_VPS_WS_URL"] = "ws://127.0.0.1:9000/ws/worker"
    base_env["WORKER_LOCAL_INTAKE_URL"] = "http://127.0.0.1:8000/parse-inventory-intake"
    base_env["WORKER_LOCAL_ASR_PARSE_URL"] = "http://127.0.0.1:8000/asr/transcribe-and-parse-intake"

    local_proc = gateway_proc = worker_proc = None
    try:
        local_proc = start_process(
            [python_bin, "-m", "uvicorn", "service.main:app", "--host", "127.0.0.1", "--port", "8000"],
            base_env,
            repo_root,
        )
        gateway_proc = start_process(
            [python_bin, "-m", "uvicorn", "service.gateway.main:app", "--host", "127.0.0.1", "--port", "9000"],
            base_env,
            repo_root,
        )
        worker_proc = start_process([python_bin, "service/worker/worker.py"], base_env, repo_root)

        wait_http_ok("http://127.0.0.1:8000/health", timeout_seconds=90)
        wait_http_ok("http://127.0.0.1:9000/health", timeout_seconds=90)
        wait_worker_online("http://127.0.0.1:9000/health", timeout_seconds=90)

        login_resp = requests.post(
            "http://127.0.0.1:9000/login",
            json={"username": "admin1", "password": "admin123"},
            timeout=10,
        )
        login_resp.raise_for_status()
        token = login_resp.json()["accessToken"]

        request_id = f"req_audio_e2e_{int(time.time())}"
        with audio_path.open("rb") as f:
            intake_resp = requests.post(
                "http://127.0.0.1:9000/intake",
                headers={"Authorization": f"Bearer {token}"},
                data={
                    "requestId": request_id,
                    "intakeType": "inventory_intake",
                    "currentTime": datetime.now().astimezone().isoformat(),
                },
                files={"audio": (audio_path.name, f, "audio/wav")},
                timeout=240,
            )

        if intake_resp.status_code != 200:
            raise RuntimeError(f"/intake failed: {intake_resp.status_code} {intake_resp.text}")

        body = intake_resp.json()
        if body.get("requestId") != request_id:
            raise RuntimeError(f"requestId mismatch: {body.get('requestId')} != {request_id}")
        if body.get("ok") is not True:
            raise RuntimeError(f"intake returned ok=false: {body}")
        if not isinstance(body.get("result"), dict):
            raise RuntimeError(f"missing result object: {body}")

        result = body["result"]
        required_keys = {"requestID", "displayName", "category", "amountText", "remark", "prodAt", "expireAt"}
        missing = sorted(required_keys - set(result.keys()))
        if missing:
            raise RuntimeError(f"result missing keys: {missing}")
        if result.get("requestID") != request_id:
            raise RuntimeError(f"result.requestID mismatch: {result.get('requestID')} != {request_id}")

        leftovers = list(upload_dir.glob(f"{request_id}.*"))
        if leftovers:
            raise RuntimeError(f"gateway temp file cleanup failed: {leftovers}")

        print("E2E audio path test passed.")
        print(f"requestId={request_id}")
        print(f"result={result}")
    finally:
        terminate_process(worker_proc)
        terminate_process(gateway_proc)
        terminate_process(local_proc)


if __name__ == "__main__":
    main()
