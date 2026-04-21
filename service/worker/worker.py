from __future__ import annotations

import asyncio
import json
import os
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
import websockets
from websockets.exceptions import InvalidStatus


@dataclass
class WorkerConfig:
    vps_ws_url: str = os.getenv("WORKER_VPS_WS_URL", "ws://127.0.0.1:9000/ws/worker")
    worker_key: str = os.getenv("WORKER_KEY", "worker-dev-key")
    local_intake_url: str = os.getenv("WORKER_LOCAL_INTAKE_URL", "http://127.0.0.1:8000/parse-inventory-intake")
    local_asr_parse_url: str = os.getenv(
        "WORKER_LOCAL_ASR_PARSE_URL",
        "http://127.0.0.1:8000/asr/transcribe-and-parse-intake",
    )
    local_timeout_seconds: int = int(os.getenv("WORKER_LOCAL_TIMEOUT_SECONDS", "60"))
    download_timeout_seconds: int = int(os.getenv("WORKER_DOWNLOAD_TIMEOUT_SECONDS", "60"))
    max_audio_duration_seconds: int = int(os.getenv("WORKER_MAX_AUDIO_DURATION_SECONDS", "120"))
    reconnect_base_seconds: float = float(os.getenv("WORKER_RECONNECT_BASE_SECONDS", "1"))
    reconnect_max_seconds: float = float(os.getenv("WORKER_RECONNECT_MAX_SECONDS", "30"))


def validate_task_message(message: dict[str, Any]) -> tuple[bool, str | None]:
    required = ["requestId", "userId", "intakeType", "currentTime"]
    for field in required:
        if field not in message:
            return False, f"Missing field: {field}"
    if not str(message.get("requestId", "")).strip():
        return False, "requestId is empty"

    raw_text = message.get("text")
    raw_audio_url = message.get("audioUrl")
    has_text = isinstance(raw_text, str) and bool(raw_text.strip())
    has_audio_url = isinstance(raw_audio_url, str) and bool(raw_audio_url.strip())
    if has_text == has_audio_url:
        return False, "Task must contain exactly one of text or audioUrl"
    return True, None


def get_audio_duration_seconds(audio_path: Path) -> float | None:
    try:
        import av

        with av.open(str(audio_path)) as container:
            if container.duration is not None:
                return float(container.duration) / 1_000_000.0
    except Exception:
        return None
    return None


def call_local_intake(task: dict[str, Any], config: WorkerConfig) -> dict[str, Any]:
    payload = {
        "intakeType": task["intakeType"],
        "currentTime": task["currentTime"],
        "text": task["text"],
        "requestID": task["requestId"],
    }
    response = requests.post(config.local_intake_url, json=payload, timeout=config.local_timeout_seconds)
    response.raise_for_status()
    return response.json()


def call_local_asr_parse(task: dict[str, Any], config: WorkerConfig) -> dict[str, Any]:
    audio_url = str(task.get("audioUrl", "")).strip()
    if not audio_url:
        raise RuntimeError("audioUrl is empty")

    headers = {"X-Worker-Key": config.worker_key}
    response = requests.get(audio_url, headers=headers, timeout=config.download_timeout_seconds)
    response.raise_for_status()

    suffix = Path(audio_url.split("?", 1)[0]).suffix or ".wav"
    temp_path = Path(tempfile.gettempdir()) / f"worker_{task['requestId']}{suffix}"
    temp_path.write_bytes(response.content)

    try:
        duration = get_audio_duration_seconds(temp_path)
        if duration is not None and duration > config.max_audio_duration_seconds:
            raise RuntimeError(
                f"Audio duration {duration:.2f}s exceeds limit {config.max_audio_duration_seconds}s"
            )

        asr_payload = {
            "requestID": task["requestId"],
            "currentTime": task["currentTime"],
            "audioPath": str(temp_path),
            "language": "auto",
            "intakeType": task["intakeType"],
        }
        asr_response = requests.post(
            config.local_asr_parse_url,
            json=asr_payload,
            timeout=config.local_timeout_seconds,
        )
        asr_response.raise_for_status()
        asr_json = asr_response.json()
        intake_result = asr_json.get("intake")
        if not isinstance(intake_result, dict):
            raise RuntimeError("Local ASR+parse response missing intake result")
        return intake_result
    finally:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except Exception:
            pass


def build_error_result(task: dict[str, Any], message: str) -> dict[str, Any]:
    return {
        "requestId": str(task.get("requestId", "")).strip(),
        "userId": int(task.get("userId", 0)) if str(task.get("userId", "")).isdigit() else 0,
        "ok": False,
        "error": message,
    }


async def handle_task(message: dict[str, Any], ws, config: WorkerConfig) -> None:
    request_id = str(message.get("requestId", "")).strip()
    print(f"[worker] received requestId={request_id}")

    valid, validation_error = validate_task_message(message)
    if not valid:
        await ws.send(json.dumps(build_error_result(message, validation_error or "Invalid task")))
        return

    try:
        raw_audio_url = message.get("audioUrl")
        has_audio_url = isinstance(raw_audio_url, str) and bool(raw_audio_url.strip())
        if has_audio_url:
            result = await asyncio.to_thread(call_local_asr_parse, message, config)
        else:
            result = await asyncio.to_thread(call_local_intake, message, config)

        outgoing = {
            "requestId": message["requestId"],
            "userId": message["userId"],
            "ok": True,
            "result": result,
        }
    except requests.Timeout:
        outgoing = build_error_result(message, "Local request timeout")
    except requests.RequestException as exc:
        outgoing = build_error_result(message, f"Local request failed: {exc}")
    except Exception as exc:
        outgoing = build_error_result(message, f"Worker internal error: {exc}")

    await ws.send(json.dumps(outgoing, ensure_ascii=False))
    print(f"[worker] finished requestId={request_id} ok={outgoing.get('ok')}")


async def worker_loop(config: WorkerConfig) -> None:
    backoff = config.reconnect_base_seconds
    headers = {"X-Worker-Key": config.worker_key}

    while True:
        try:
            print(f"[worker] connecting to {config.vps_ws_url}")
            async with websockets.connect(
                config.vps_ws_url,
                additional_headers=headers,
                ping_interval=20,
                ping_timeout=20,
                close_timeout=5,
            ) as ws:
                print("[worker] connected")
                backoff = config.reconnect_base_seconds
                async for raw_message in ws:
                    try:
                        message = json.loads(raw_message)
                    except json.JSONDecodeError:
                        await ws.send(json.dumps(build_error_result({}, "Invalid JSON task payload")))
                        continue
                    await handle_task(message, ws, config)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if isinstance(exc, InvalidStatus):
                status_code = int(getattr(getattr(exc, "response", None), "status_code", 0))
                if status_code == 403:
                    print(
                        "[worker] connection rejected: HTTP 403 (Worker Key invalid or mismatched with gateway)"
                    )
                else:
                    print(f"[worker] connection rejected: HTTP {status_code}")
            else:
                print(f"[worker] connection error: {exc}")
                traceback.print_exc()
            print(f"[worker] reconnecting in {backoff:.1f}s")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, config.reconnect_max_seconds)


def main() -> None:
    config = WorkerConfig()
    asyncio.run(worker_loop(config))


if __name__ == "__main__":
    main()
