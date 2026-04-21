from __future__ import annotations

import os
import json
import re
import threading
import time
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Literal

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

OLLAMA_CHAT_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODEL = "gemma4:e2b"
OLLAMA_TIMEOUT_SECONDS = 180
WARMUP_DEFAULT_KEEPALIVE_ENABLED = os.getenv("WARMUP_KEEPALIVE_ENABLED", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
WARMUP_DEFAULT_INTERVAL_SECONDS = int(os.getenv("WARMUP_KEEPALIVE_INTERVAL_SECONDS", "1200"))
WARMUP_INTERVAL_MIN_SECONDS = 300
WARMUP_INTERVAL_MAX_SECONDS = 3600
WARMUP_OLLAMA_TIMEOUT_SECONDS = int(os.getenv("WARMUP_OLLAMA_TIMEOUT_SECONDS", "45"))
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "intake_agent.md"
ASR_DEFAULT_MODEL_SIZE = "small"
ASR_DEFAULT_DEVICE = "cpu"
ASR_DEFAULT_COMPUTE_TYPE = "int8"
SUPPORTED_AUDIO_EXTENSIONS = {
    ".wav",
    ".mp3",
    ".m4a",
    ".flac",
    ".ogg",
    ".aac",
    ".wma",
    ".webm",
    ".mp4",
}

ALLOWED_CATEGORIES = {
    "MEAT",
    "FISH",
    "VEG",
    "GRAIN",
    "SEASON",
    "DRUG",
    "OTHER",
}


def load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8").strip()
    except FileNotFoundError as exc:
        raise RuntimeError(f"Prompt file not found: {PROMPT_PATH}") from exc


def normalize_iso8601(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, date):
        return f"{value.isoformat()}T00:00:00"

    text = str(value).strip()
    if not text or text.lower() == "null":
        return None

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return f"{text}T00:00:00"

    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None

    return dt.replace(microsecond=0).isoformat()


def detect_language_hint(text: str) -> str:
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_count = len(re.findall(r"[A-Za-z]", text))
    if cjk_count > latin_count:
        return "zh"
    if latin_count > cjk_count:
        return "en"
    return "auto"


def extract_json_object(raw_text: str) -> dict[str, Any]:
    decoder = json.JSONDecoder()
    candidates = re.findall(r"```(?:json)?\s*(.*?)```", raw_text, flags=re.IGNORECASE | re.DOTALL)
    candidates.append(raw_text)

    for candidate in candidates:
        for match in re.finditer(r"[\{\[]", candidate):
            start = match.start()
            try:
                obj, _ = decoder.raw_decode(candidate[start:])
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                return obj
            if isinstance(obj, list):
                raise HTTPException(
                    status_code=422,
                    detail="Model response must be a single JSON object, not an array.",
                )

    raise HTTPException(
        status_code=422,
        detail="Model response does not contain a valid single JSON object.",
    )


def call_ollama(system_prompt: str, user_content: str) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    try:
        response = requests.post(OLLAMA_CHAT_URL, json=payload, timeout=OLLAMA_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Failed to call Ollama: {exc}") from exc

    try:
        response_json = response.json()
        content = response_json["message"]["content"]
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=502,
            detail="Ollama response format is invalid.",
        ) from exc

    if not isinstance(content, str) or not content.strip():
        raise HTTPException(status_code=502, detail="Ollama returned empty content.")
    return content


def call_ollama_light_ping() -> None:
    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "messages": [
            {"role": "system", "content": "Warmup ping."},
            {"role": "user", "content": "ping"},
        ],
    }
    try:
        response = requests.post(OLLAMA_CHAT_URL, json=payload, timeout=WARMUP_OLLAMA_TIMEOUT_SECONDS)
        response.raise_for_status()
        _ = response.json()
    except requests.RequestException as exc:
        raise RuntimeError(f"Ollama warmup request failed: {exc}") from exc
    except ValueError as exc:
        raise RuntimeError("Ollama warmup response is not valid JSON.") from exc


@lru_cache(maxsize=1)
def get_asr_model():
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise HTTPException(
            status_code=500,
            detail="faster-whisper is not installed. Please install service dependencies first.",
        ) from exc

    try:
        return WhisperModel(
            ASR_DEFAULT_MODEL_SIZE,
            device=ASR_DEFAULT_DEVICE,
            compute_type=ASR_DEFAULT_COMPUTE_TYPE,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to load ASR model: {exc}") from exc


class InventoryIntakeInput(BaseModel):
    intakeType: Literal["inventory_intake"]
    currentTime: datetime
    text: str = Field(min_length=1)
    requestID: str = Field(min_length=1)


class InventoryIntakeOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    requestID: str = ""
    displayName: str = ""
    category: str = "OTHER"
    amountText: str = ""
    remark: str = ""
    prodAt: str | None = None
    expireAt: str | None = None

    @field_validator("requestID", "displayName", "amountText", "remark", mode="before")
    @classmethod
    def normalize_text_fields(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("category", mode="before")
    @classmethod
    def normalize_category(cls, value: Any) -> str:
        candidate = str(value).strip().upper() if value is not None else "OTHER"
        return candidate if candidate in ALLOWED_CATEGORIES else "OTHER"

    @field_validator("prodAt", "expireAt", mode="before")
    @classmethod
    def normalize_time_fields(cls, value: Any) -> str | None:
        return normalize_iso8601(value)


class ASRTranscribeInput(BaseModel):
    requestID: str = Field(min_length=1)
    currentTime: datetime
    audioPath: str = Field(min_length=1)
    language: str = "auto"

    @field_validator("requestID", "audioPath", mode="before")
    @classmethod
    def normalize_base_fields(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("language", mode="before")
    @classmethod
    def normalize_language(cls, value: Any) -> str:
        if value is None:
            return "auto"
        text = str(value).strip().lower()
        return text if text else "auto"


class ASRSegment(BaseModel):
    start: float
    end: float
    text: str = ""

    @field_validator("text", mode="before")
    @classmethod
    def normalize_text(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()


class ASRTranscribeOutput(BaseModel):
    requestID: str = ""
    text: str = ""
    detectedLanguage: str = "unknown"
    segments: list[ASRSegment] | None = None
    durationMs: int = 0

    @field_validator("requestID", "text", "detectedLanguage", mode="before")
    @classmethod
    def normalize_text_fields(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()


class ASRToInventoryInput(ASRTranscribeInput):
    intakeType: Literal["inventory_intake"] = "inventory_intake"


class ASRToInventoryOutput(BaseModel):
    asr: ASRTranscribeOutput
    intake: InventoryIntakeOutput


class WarmupConfigInput(BaseModel):
    keepaliveEnabled: bool
    intervalSeconds: int = Field(ge=WARMUP_INTERVAL_MIN_SECONDS, le=WARMUP_INTERVAL_MAX_SECONDS)


class WarmupStatusResponse(BaseModel):
    status: Literal["idle", "warming", "ready", "error"]
    keepaliveEnabled: bool
    intervalSeconds: int
    lastWarmupAt: str | None = None
    lastKeepaliveAt: str | None = None
    lastError: str | None = None


class WarmupRunResponse(BaseModel):
    started: bool
    status: Literal["idle", "warming", "ready", "error"]


class WarmupManager:
    def __init__(
        self,
        *,
        asr_loader: Callable[[], Any],
        ollama_pinger: Callable[[], None],
        keepalive_enabled: bool = False,
        interval_seconds: int = 1200,
    ) -> None:
        self._asr_loader = asr_loader
        self._ollama_pinger = ollama_pinger

        self._lock = threading.Lock()
        self._state: Literal["idle", "warming", "ready", "error"] = "idle"
        self._keepalive_enabled = keepalive_enabled
        self._interval_seconds = interval_seconds
        self._last_warmup_at: str | None = None
        self._last_keepalive_at: str | None = None
        self._last_error: str | None = None
        self._last_keepalive_tick = time.monotonic()

        self._keepalive_thread = threading.Thread(target=self._keepalive_loop, daemon=True)
        self._keepalive_thread.start()

    @staticmethod
    def _now_iso() -> str:
        return datetime.now().replace(microsecond=0).isoformat()

    def get_status(self) -> WarmupStatusResponse:
        with self._lock:
            return WarmupStatusResponse(
                status=self._state,
                keepaliveEnabled=self._keepalive_enabled,
                intervalSeconds=self._interval_seconds,
                lastWarmupAt=self._last_warmup_at,
                lastKeepaliveAt=self._last_keepalive_at,
                lastError=self._last_error,
            )

    def configure(self, keepalive_enabled: bool, interval_seconds: int) -> WarmupStatusResponse:
        with self._lock:
            self._keepalive_enabled = keepalive_enabled
            self._interval_seconds = interval_seconds
            self._last_keepalive_tick = time.monotonic()
        print(
            "[warmup] config updated:",
            f"keepaliveEnabled={keepalive_enabled}",
            f"intervalSeconds={interval_seconds}",
        )
        return self.get_status()

    def run_async(self) -> bool:
        with self._lock:
            if self._state == "warming":
                return False
            self._state = "warming"
            self._last_error = None

        worker = threading.Thread(target=self._run_warmup_sync, daemon=True)
        worker.start()
        return True

    def _run_warmup_sync(self) -> None:
        started = time.perf_counter()
        print("[warmup] run started")
        try:
            self._asr_loader()
            self._ollama_pinger()
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            with self._lock:
                self._state = "ready"
                self._last_error = None
                self._last_warmup_at = self._now_iso()
                self._last_keepalive_tick = time.monotonic()
            print(f"[warmup] run completed in {elapsed_ms}ms")
        except Exception as exc:
            with self._lock:
                self._state = "error"
                self._last_error = str(exc)
            print(f"[warmup] run failed: {exc}")

    def _keepalive_loop(self) -> None:
        while True:
            time.sleep(1.0)
            with self._lock:
                keepalive_enabled = self._keepalive_enabled
                interval_seconds = self._interval_seconds
                state = self._state
                last_tick = self._last_keepalive_tick

            if not keepalive_enabled or state != "ready":
                continue
            if time.monotonic() - last_tick < interval_seconds:
                continue

            try:
                self._ollama_pinger()
                now_iso = self._now_iso()
                with self._lock:
                    self._last_keepalive_at = now_iso
                    self._last_keepalive_tick = time.monotonic()
                    self._last_error = None
                print(f"[warmup] keepalive ping ok at {now_iso}")
            except Exception as exc:
                with self._lock:
                    self._state = "error"
                    self._last_error = f"Keepalive failed: {exc}"
                    self._last_keepalive_tick = time.monotonic()
                print(f"[warmup] keepalive ping failed: {exc}")


def transcribe_local_audio(payload: ASRTranscribeInput) -> ASRTranscribeOutput:
    audio_path = Path(payload.audioPath).expanduser()
    if not audio_path.exists() or not audio_path.is_file():
        raise HTTPException(status_code=404, detail=f"Audio file not found: {audio_path}")

    extension = audio_path.suffix.lower()
    if extension and extension not in SUPPORTED_AUDIO_EXTENSIONS:
        raise HTTPException(status_code=415, detail=f"Unsupported audio format: {extension}")

    model = get_asr_model()
    language = None if payload.language == "auto" else payload.language
    started_at = time.perf_counter()

    try:
        segments_iter, info = model.transcribe(str(audio_path), language=language)
        segments: list[ASRSegment] = []
        raw_text_parts: list[str] = []
        for item in segments_iter:
            item_text = str(getattr(item, "text", "") or "")
            raw_text_parts.append(item_text)
            segments.append(
                ASRSegment(
                    start=float(getattr(item, "start", 0.0)),
                    end=float(getattr(item, "end", 0.0)),
                    text=item_text,
                )
            )
    except HTTPException:
        raise
    except Exception as exc:
        lowered = str(exc).lower()
        if "ffmpeg" in lowered or "unsupported" in lowered or "invalid data" in lowered:
            raise HTTPException(status_code=415, detail=f"Unsupported or unreadable audio file: {audio_path}") from exc
        raise HTTPException(status_code=500, detail=f"ASR transcription failed: {exc}") from exc

    duration_ms = int((time.perf_counter() - started_at) * 1000)
    detected_language = str(getattr(info, "language", "") or "").strip()
    if not detected_language:
        detected_language = payload.language if payload.language != "auto" else "unknown"

    return ASRTranscribeOutput(
        requestID=payload.requestID,
        text="".join(raw_text_parts).strip(),
        detectedLanguage=detected_language,
        segments=segments if segments else None,
        durationMs=duration_ms,
    )


app = FastAPI(title="Inventory Intake Parser", version="0.1.0")
SYSTEM_PROMPT = load_system_prompt()
warmup_manager = WarmupManager(
    asr_loader=get_asr_model,
    ollama_pinger=call_ollama_light_ping,
    keepalive_enabled=WARMUP_DEFAULT_KEEPALIVE_ENABLED,
    interval_seconds=max(WARMUP_INTERVAL_MIN_SECONDS, min(WARMUP_DEFAULT_INTERVAL_SECONDS, WARMUP_INTERVAL_MAX_SECONDS)),
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "model": OLLAMA_MODEL}


@app.get("/warmup/status", response_model=WarmupStatusResponse)
def warmup_status() -> WarmupStatusResponse:
    return warmup_manager.get_status()


@app.post("/warmup/config", response_model=WarmupStatusResponse)
def warmup_config(payload: WarmupConfigInput) -> WarmupStatusResponse:
    return warmup_manager.configure(
        keepalive_enabled=payload.keepaliveEnabled,
        interval_seconds=payload.intervalSeconds,
    )


@app.post("/warmup/run", response_model=WarmupRunResponse)
def warmup_run() -> WarmupRunResponse:
    started = warmup_manager.run_async()
    status = warmup_manager.get_status()
    return WarmupRunResponse(started=started, status=status.status)


@app.post("/asr/transcribe-local", response_model=ASRTranscribeOutput)
def asr_transcribe_local(payload: ASRTranscribeInput) -> ASRTranscribeOutput:
    return transcribe_local_audio(payload)


@app.post("/asr/transcribe-and-parse-intake", response_model=ASRToInventoryOutput)
def asr_transcribe_and_parse_intake(payload: ASRToInventoryInput) -> ASRToInventoryOutput:
    asr_result = transcribe_local_audio(payload)
    if not asr_result.text.strip():
        raise HTTPException(status_code=422, detail="ASR produced empty text, cannot parse inventory intake.")

    intake_result = parse_inventory_intake(
        InventoryIntakeInput(
            intakeType=payload.intakeType,
            currentTime=payload.currentTime,
            text=asr_result.text,
            requestID=payload.requestID,
        )
    )
    return ASRToInventoryOutput(asr=asr_result, intake=intake_result)


@app.post("/parse-inventory-intake", response_model=InventoryIntakeOutput)
def parse_inventory_intake(payload: InventoryIntakeInput) -> InventoryIntakeOutput:
    language_hint = detect_language_hint(payload.text)
    user_payload = payload.model_dump(mode="json")
    user_payload["languageHint"] = language_hint
    user_content = json.dumps(user_payload, ensure_ascii=False)
    model_text = call_ollama(system_prompt=SYSTEM_PROMPT, user_content=user_content)
    model_object = extract_json_object(model_text)
    # requestID is trace metadata from caller/VPS; always keep it authoritative from input.
    model_object["requestID"] = payload.requestID
    return InventoryIntakeOutput.model_validate(model_object)
