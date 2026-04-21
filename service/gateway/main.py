from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

DB_PATH = Path(__file__).resolve().parent / "gateway.db"
UPLOAD_DIR = Path(os.getenv("GATEWAY_UPLOAD_DIR", str(Path(__file__).resolve().parent / "uploads")))

JWT_SECRET = os.getenv("GATEWAY_JWT_SECRET", "dev-change-me-please-use-at-least-32-bytes")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_SECONDS = int(os.getenv("GATEWAY_ACCESS_TOKEN_EXPIRE_SECONDS", "86400"))
LOGIN_RATE_LIMIT_PER_MINUTE = int(os.getenv("GATEWAY_LOGIN_RATE_LIMIT_PER_MINUTE", "10"))
INTAKE_RATE_LIMIT_SECONDS = int(os.getenv("GATEWAY_INTAKE_RATE_LIMIT_SECONDS", "10"))
INTAKE_TIMEOUT_SECONDS = int(os.getenv("GATEWAY_INTAKE_TIMEOUT_SECONDS", "60"))
WORKER_KEY = os.getenv("GATEWAY_WORKER_KEY", "worker-dev-key")
GATEWAY_PUBLIC_BASE_URL = os.getenv("GATEWAY_PUBLIC_BASE_URL", "").strip()

MAX_AUDIO_SIZE_BYTES = int(os.getenv("GATEWAY_MAX_AUDIO_SIZE_BYTES", str(20 * 1024 * 1024)))
ALLOWED_AUDIO_EXTENSIONS = {".wav", ".m4a", ".mp3"}
GATEWAY_ENV = os.getenv("GATEWAY_ENV", "development").strip().lower()
GATEWAY_BOOTSTRAP_USERS = os.getenv("GATEWAY_BOOTSTRAP_USERS", "").strip()

# Development-only fallback users. In production, do not rely on this fallback.
DEFAULT_PRESET_USERS = [
    ("admin1", "admin123"),
    ("admin2", "admin123"),
    ("admin3", "admin123"),
    ("admin4", "admin123"),
]


def load_bootstrap_users() -> list[tuple[str, str]]:
    """
    Return initial users for DB bootstrap.

    Priority:
    1) GATEWAY_BOOTSTRAP_USERS (format: "user1:pwd1,user2:pwd2")
    2) DEFAULT_PRESET_USERS for non-production environments only
    3) Empty list in production when explicit bootstrap users are not provided
    """
    if GATEWAY_BOOTSTRAP_USERS:
        pairs: list[tuple[str, str]] = []
        for token in GATEWAY_BOOTSTRAP_USERS.split(","):
            item = token.strip()
            if not item:
                continue
            username, sep, password = item.partition(":")
            username = username.strip()
            password = password.strip()
            if sep != ":" or not username or not password:
                raise RuntimeError(
                    "Invalid GATEWAY_BOOTSTRAP_USERS format. Expected: user1:pwd1,user2:pwd2"
                )
            pairs.append((username, password))
        if not pairs:
            raise RuntimeError("GATEWAY_BOOTSTRAP_USERS is set but no valid users were parsed.")
        return pairs

    if GATEWAY_ENV in {"prod", "production"}:
        return []

    return DEFAULT_PRESET_USERS


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_utc_now() -> str:
    return utc_now().isoformat()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
    return f"{salt}${derived.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        salt, expected_hash = password_hash.split("$", 1)
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000).hex()
    return hmac.compare_digest(actual, expected_hash)


def get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    bootstrap_users = load_bootstrap_users()
    with get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                active_session_id TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()

        for username, password in bootstrap_users:
            exists = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
            if exists:
                continue
            conn.execute(
                "INSERT INTO users (username, password_hash, role, active_session_id, created_at) VALUES (?, ?, ?, ?, ?)",
                (username, hash_password(password), "admin", None, format_utc_now()),
            )
        conn.commit()


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class LoginResponse(BaseModel):
    accessToken: str
    expiresIn: int


class IntakeRequest(BaseModel):
    requestId: str = Field(min_length=1)
    intakeType: str = "inventory_intake"
    currentTime: str
    text: str | None = None
    audioUrl: str | None = None


class IntakeResponse(BaseModel):
    requestId: str
    ok: bool
    result: dict[str, Any] | None = None
    error: str | None = None


class WorkerTask(BaseModel):
    requestId: str
    userId: int
    intakeType: str
    currentTime: str
    text: str | None = None
    audioUrl: str | None = None


class WorkerResult(BaseModel):
    requestId: str
    userId: int
    ok: bool
    result: dict[str, Any] | None = None
    error: str | None = None


class WorkerConnectionManager:
    def __init__(self) -> None:
        self._worker: WebSocket | None = None
        self._lock = asyncio.Lock()

    async def set_worker(self, websocket: WebSocket) -> None:
        async with self._lock:
            if self._worker and self._worker is not websocket:
                try:
                    await self._worker.close(code=1000)
                except Exception:
                    pass
            self._worker = websocket

    async def clear_worker(self, websocket: WebSocket) -> None:
        async with self._lock:
            if self._worker is websocket:
                self._worker = None

    async def send_task(self, task: WorkerTask) -> None:
        async with self._lock:
            if self._worker is None:
                raise HTTPException(status_code=503, detail="No online worker available.")
            try:
                await self._worker.send_json(task.model_dump())
            except Exception as exc:
                self._worker = None
                raise HTTPException(status_code=503, detail=f"Failed to send task to worker: {exc}") from exc

    async def is_online(self) -> bool:
        async with self._lock:
            return self._worker is not None


class SimpleRateLimiter:
    def __init__(self) -> None:
        self._login_window: dict[str, list[float]] = {}
        self._last_intake_ts: dict[int, float] = {}

    def check_login(self, key: str) -> None:
        now = time.time()
        window_start = now - 60
        timestamps = [ts for ts in self._login_window.get(key, []) if ts >= window_start]
        if len(timestamps) >= LOGIN_RATE_LIMIT_PER_MINUTE:
            raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")
        timestamps.append(now)
        self._login_window[key] = timestamps

    def check_intake(self, user_id: int) -> None:
        now = time.time()
        last_ts = self._last_intake_ts.get(user_id)
        if last_ts is not None and now - last_ts < INTAKE_RATE_LIMIT_SECONDS:
            raise HTTPException(status_code=429, detail="Too many intake requests. Please slow down.")
        self._last_intake_ts[user_id] = now


def create_access_token(user_id: int, session_id: str) -> str:
    expires_at = utc_now() + timedelta(seconds=ACCESS_TOKEN_EXPIRE_SECONDS)
    payload = {
        "sub": str(user_id),
        "sessionId": session_id,
        "exp": expires_at,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token.") from exc


def load_user_by_id(user_id: int) -> sqlite3.Row | None:
    with get_db_connection() as conn:
        return conn.execute(
            "SELECT id, username, role, active_session_id FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()


def get_current_user(authorization: str = Header(default="")) -> sqlite3.Row:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token.")
    token = authorization[len("Bearer ") :].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing bearer token.")

    claims = decode_access_token(token)
    user_id_text = str(claims.get("sub", "")).strip()
    session_id = str(claims.get("sessionId", "")).strip()

    if not user_id_text.isdigit() or not session_id:
        raise HTTPException(status_code=401, detail="Invalid token payload.")

    user = load_user_by_id(int(user_id_text))
    if user is None:
        raise HTTPException(status_code=401, detail="User not found.")
    if user["active_session_id"] != session_id:
        raise HTTPException(status_code=401, detail="Session is no longer active.")
    return user


def build_audio_url(request: Request, request_id: str) -> str:
    if GATEWAY_PUBLIC_BASE_URL:
        return f"{GATEWAY_PUBLIC_BASE_URL.rstrip('/')}/worker/audio/{request_id}"
    return f"{str(request.base_url).rstrip('/')}/worker/audio/{request_id}"


async def cleanup_audio_file(path: Path | None) -> None:
    if path is None:
        return
    try:
        if path.exists():
            path.unlink()
    except Exception:
        pass


async def save_uploaded_audio(request_id: str, audio: UploadFile) -> Path:
    suffix = Path(audio.filename or "").suffix.lower()
    if suffix not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(status_code=415, detail=f"Unsupported audio format: {suffix or 'unknown'}")

    target_path = UPLOAD_DIR / f"{request_id}{suffix}"
    total_bytes = 0
    try:
        with target_path.open("wb") as f:
            while True:
                chunk = await audio.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_AUDIO_SIZE_BYTES:
                    raise HTTPException(status_code=413, detail="Audio file too large.")
                f.write(chunk)
    finally:
        await audio.close()

    return target_path


async def parse_intake_payload(request: Request) -> tuple[IntakeRequest, Path | None]:
    content_type = request.headers.get("content-type", "").lower()
    audio_path: Path | None = None

    if "application/json" in content_type:
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON body.") from exc

        request_id = str(payload.get("requestId", "")).strip()
        intake_type = str(payload.get("intakeType", "inventory_intake")).strip() or "inventory_intake"
        current_time = str(payload.get("currentTime", "")).strip()
        text = str(payload.get("text", "")).strip() or None
    elif "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        request_id = str(form.get("requestId", "")).strip()
        intake_type = str(form.get("intakeType", "inventory_intake")).strip() or "inventory_intake"
        current_time = str(form.get("currentTime", "")).strip()
        raw_text = form.get("text")
        text = str(raw_text).strip() if raw_text is not None else ""
        text = text or None
        raw_audio = form.get("audio")
        has_audio_upload = raw_audio is not None and bool(getattr(raw_audio, "filename", ""))
    else:
        raise HTTPException(status_code=415, detail="Unsupported content type.")

    if not request_id:
        raise HTTPException(status_code=422, detail="requestId is required.")
    if not current_time:
        raise HTTPException(status_code=422, detail="currentTime is required.")

    has_text = bool(text and text.strip())
    has_audio = bool(has_audio_upload) if ("multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type) else False
    if has_text == has_audio:
        if has_text:
            raise HTTPException(status_code=422, detail="Provide either text or audio, not both.")
        raise HTTPException(status_code=422, detail="Either text or audio must be provided.")

    if ("multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type) and has_audio:
        if isinstance(raw_audio, UploadFile):
            audio_upload = raw_audio
        else:
            # request.form() returns Starlette UploadFile objects; handle by attribute contract.
            audio_upload = raw_audio  # type: ignore[assignment]
        audio_path = await save_uploaded_audio(request_id, audio_upload)

    return (
        IntakeRequest(
            requestId=request_id,
            intakeType=intake_type,
            currentTime=current_time,
            text=text,
            audioUrl=None,
        ),
        audio_path,
    )


app = FastAPI(title="SFsys VPS Gateway", version="0.2.0")
worker_manager = WorkerConnectionManager()
rate_limiter = SimpleRateLimiter()
pending_results: dict[str, asyncio.Future[WorkerResult]] = {}
pending_audio_files: dict[str, Path] = {}
pending_lock = asyncio.Lock()


@app.on_event("startup")
async def on_startup() -> None:
    init_db()


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "workerOnline": await worker_manager.is_online(),
        "pendingCount": len(pending_results),
        "uploadDir": str(UPLOAD_DIR),
    }


@app.post("/login", response_model=LoginResponse)
async def login(payload: LoginRequest) -> LoginResponse:
    username = payload.username.strip()
    password = payload.password
    rate_limiter.check_login(username.lower())

    with get_db_connection() as conn:
        user = conn.execute(
            "SELECT id, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if user is None or not verify_password(password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid username or password.")

        session_id = secrets.token_hex(16)
        conn.execute(
            "UPDATE users SET active_session_id = ? WHERE id = ?",
            (session_id, user["id"]),
        )
        conn.commit()

    token = create_access_token(user_id=int(user["id"]), session_id=session_id)
    return LoginResponse(accessToken=token, expiresIn=ACCESS_TOKEN_EXPIRE_SECONDS)


@app.post("/intake", response_model=IntakeResponse)
async def intake(request: Request, current_user: sqlite3.Row = Depends(get_current_user)) -> IntakeResponse:
    user_id = int(current_user["id"])
    rate_limiter.check_intake(user_id)
    payload, audio_path = await parse_intake_payload(request)

    task = WorkerTask(
        requestId=payload.requestId,
        userId=user_id,
        intakeType=payload.intakeType,
        currentTime=payload.currentTime,
        text=payload.text,
        audioUrl=build_audio_url(request, payload.requestId) if audio_path is not None else None,
    )

    async with pending_lock:
        if task.requestId in pending_results:
            await cleanup_audio_file(audio_path)
            raise HTTPException(status_code=409, detail="requestId is already in progress.")
        fut: asyncio.Future[WorkerResult] = asyncio.get_running_loop().create_future()
        pending_results[task.requestId] = fut
        if audio_path is not None:
            pending_audio_files[task.requestId] = audio_path

    try:
        await worker_manager.send_task(task)
        worker_result = await asyncio.wait_for(fut, timeout=INTAKE_TIMEOUT_SECONDS)
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Worker response timeout.") from exc
    finally:
        file_to_delete: Path | None = None
        async with pending_lock:
            pending_results.pop(task.requestId, None)
            file_to_delete = pending_audio_files.pop(task.requestId, None)
        await cleanup_audio_file(file_to_delete or audio_path)

    return IntakeResponse(
        requestId=task.requestId,
        ok=worker_result.ok,
        result=worker_result.result,
        error=worker_result.error,
    )


@app.get("/worker/audio/{request_id}")
async def worker_download_audio(request_id: str, x_worker_key: str = Header(default="")):
    if x_worker_key != WORKER_KEY:
        raise HTTPException(status_code=401, detail="Invalid worker key.")

    async with pending_lock:
        file_path = pending_audio_files.get(request_id)
    if file_path is None or not file_path.exists():
        raise HTTPException(status_code=404, detail="Audio file not found.")

    return FileResponse(path=str(file_path), filename=file_path.name, media_type="application/octet-stream")


@app.websocket("/ws/worker")
async def ws_worker(websocket: WebSocket) -> None:
    x_worker_key = websocket.headers.get("x-worker-key", "")
    if x_worker_key != WORKER_KEY:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid worker key.")
        return

    await websocket.accept()
    await worker_manager.set_worker(websocket)
    print("worker connected")

    try:
        while True:
            incoming = await websocket.receive_json()
            try:
                result = WorkerResult.model_validate(incoming)
            except Exception:
                continue
            async with pending_lock:
                fut = pending_results.get(result.requestId)
            if fut is not None and not fut.done():
                fut.set_result(result)
    except WebSocketDisconnect:
        print("worker disconnected")
    finally:
        await worker_manager.clear_worker(websocket)
