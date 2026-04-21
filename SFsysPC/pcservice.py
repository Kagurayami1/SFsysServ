from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, urlunparse
from urllib.request import Request, urlopen

from PyQt6.QtCore import QProcess, QProcessEnvironment, QTimer, Qt
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

APP_TITLE = "SFsys PC 端控制台"
LOCAL_API_HEALTH_URL = "http://127.0.0.1:8000/health"
LOCAL_API_WARMUP_STATUS_URL = "http://127.0.0.1:8000/warmup/status"
LOCAL_API_WARMUP_CONFIG_URL = "http://127.0.0.1:8000/warmup/config"
LOCAL_API_WARMUP_RUN_URL = "http://127.0.0.1:8000/warmup/run"
DEFAULT_GATEWAY_HEALTH_URL = "http://154.21.88.68:9000/health"

WARMUP_STARTUP_TIMEOUT_SECONDS = 300
WARMUP_DEFAULT_INTERVAL_SECONDS = 1200
WARMUP_INTERVAL_MIN_SECONDS = 300
WARMUP_INTERVAL_MAX_SECONDS = 3600


def parse_bool(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _detect_project_root() -> Path:
    candidates: list[Path] = []
    env_root = os.getenv("SFSYS_PROJECT_ROOT", "").strip()
    if env_root:
        candidates.append(Path(env_root).expanduser())

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend([exe_dir, exe_dir.parent, exe_dir.parent.parent])

    script_dir = Path(__file__).resolve().parent
    candidates.extend([script_dir, script_dir.parent, script_dir.parent.parent])

    for candidate in candidates:
        marker = candidate / "service" / "main.py"
        if marker.exists():
            return candidate

    return Path(__file__).resolve().parents[1]


PROJECT_ROOT = _detect_project_root()
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "pcservice.config.json"


@dataclass
class WorkerEnvConfig:
    vps_ws_url: str = os.getenv("WORKER_VPS_WS_URL", "ws://154.21.88.68:9000/ws/worker")
    worker_key: str = os.getenv("WORKER_KEY", "worker-dev-key")
    local_intake_url: str = os.getenv("WORKER_LOCAL_INTAKE_URL", "http://127.0.0.1:8000/parse-inventory-intake")
    local_asr_parse_url: str = os.getenv(
        "WORKER_LOCAL_ASR_PARSE_URL",
        "http://127.0.0.1:8000/asr/transcribe-and-parse-intake",
    )
    local_timeout_seconds: str = os.getenv("WORKER_LOCAL_TIMEOUT_SECONDS", "120")
    reconnect_base_seconds: str = os.getenv("WORKER_RECONNECT_BASE_SECONDS", "1")
    reconnect_max_seconds: str = os.getenv("WORKER_RECONNECT_MAX_SECONDS", "30")
    gateway_health_url: str = os.getenv("GATEWAY_HEALTH_URL", DEFAULT_GATEWAY_HEALTH_URL)
    model_keepalive_enabled: bool = parse_bool(os.getenv("MODEL_KEEPALIVE_ENABLED", "false"))
    model_keepalive_interval_seconds: str = os.getenv(
        "MODEL_KEEPALIVE_INTERVAL_SECONDS",
        str(WARMUP_DEFAULT_INTERVAL_SECONDS),
    )
    worker_start_after_warmup: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "WorkerEnvConfig":
        return cls(
            vps_ws_url=str(data.get("vps_ws_url", cls.vps_ws_url)).strip() or cls.vps_ws_url,
            worker_key=str(data.get("worker_key", cls.worker_key)).strip() or cls.worker_key,
            local_intake_url=str(data.get("local_intake_url", cls.local_intake_url)).strip() or cls.local_intake_url,
            local_asr_parse_url=str(data.get("local_asr_parse_url", cls.local_asr_parse_url)).strip()
            or cls.local_asr_parse_url,
            local_timeout_seconds=str(data.get("local_timeout_seconds", cls.local_timeout_seconds)).strip()
            or cls.local_timeout_seconds,
            reconnect_base_seconds=str(data.get("reconnect_base_seconds", cls.reconnect_base_seconds)).strip()
            or cls.reconnect_base_seconds,
            reconnect_max_seconds=str(data.get("reconnect_max_seconds", cls.reconnect_max_seconds)).strip()
            or cls.reconnect_max_seconds,
            gateway_health_url=str(data.get("gateway_health_url", cls.gateway_health_url)).strip()
            or cls.gateway_health_url,
            model_keepalive_enabled=parse_bool(
                data.get("model_keepalive_enabled", cls.model_keepalive_enabled),
                cls.model_keepalive_enabled,
            ),
            model_keepalive_interval_seconds=str(
                data.get("model_keepalive_interval_seconds", cls.model_keepalive_interval_seconds)
            ).strip()
            or cls.model_keepalive_interval_seconds,
            worker_start_after_warmup=parse_bool(data.get("worker_start_after_warmup", True), True),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "vps_ws_url": self.vps_ws_url,
            "worker_key": self.worker_key,
            "local_intake_url": self.local_intake_url,
            "local_asr_parse_url": self.local_asr_parse_url,
            "local_timeout_seconds": self.local_timeout_seconds,
            "reconnect_base_seconds": self.reconnect_base_seconds,
            "reconnect_max_seconds": self.reconnect_max_seconds,
            "gateway_health_url": self.gateway_health_url,
            "model_keepalive_enabled": self.model_keepalive_enabled,
            "model_keepalive_interval_seconds": self.model_keepalive_interval_seconds,
            "worker_start_after_warmup": self.worker_start_after_warmup,
        }

class ServiceProcess:
    def __init__(self, name: str, parent: QWidget, log_widget: QPlainTextEdit) -> None:
        self.name = name
        self._log_widget = log_widget
        self._process = QProcess(parent)
        self._process.readyReadStandardOutput.connect(self._on_stdout)
        self._process.readyReadStandardError.connect(self._on_stderr)
        self._process.errorOccurred.connect(self._on_error)
        self._process.finished.connect(self._on_finished)

    def is_running(self) -> bool:
        return self._process.state() != QProcess.ProcessState.NotRunning

    def start(
        self,
        program: str,
        args: list[str],
        workdir: Path,
        env_vars: dict[str, str] | None = None,
    ) -> None:
        if self.is_running():
            return
        env = QProcessEnvironment.systemEnvironment()
        if env_vars:
            for key, value in env_vars.items():
                env.insert(key, value)
        self._process.setProcessEnvironment(env)
        self._process.setWorkingDirectory(str(workdir))
        self._process.start(program, args)
        if not self._process.waitForStarted(5000):
            raise RuntimeError(f"{self.name} 启动失败")
        self._append_log(f"[{self.name}] 已启动: {program} {' '.join(args)}")

    def stop(self) -> None:
        if not self.is_running():
            return
        self._append_log(f"[{self.name}] 正在停止...")
        self._process.terminate()
        if not self._process.waitForFinished(5000):
            self._append_log(f"[{self.name}] 终止超时，执行强制结束")
            self._process.kill()
            self._process.waitForFinished(3000)

    def _append_log(self, text: str) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        self._log_widget.appendPlainText(f"{now} {text}")
        self._trim_logs()

    def _trim_logs(self) -> None:
        max_blocks = 1200
        doc = self._log_widget.document()
        if doc.blockCount() <= max_blocks:
            return
        cursor = self._log_widget.textCursor()
        cursor.movePosition(cursor.MoveOperation.Start)
        for _ in range(doc.blockCount() - max_blocks):
            cursor.select(cursor.SelectionType.LineUnderCursor)
            cursor.removeSelectedText()
            cursor.deleteChar()

    def _on_stdout(self) -> None:
        data = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        if data:
            self._append_log(data)

    def _on_stderr(self) -> None:
        data = bytes(self._process.readAllStandardError()).decode("utf-8", errors="replace").strip()
        if data:
            self._append_log(data)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        self._append_log(f"[{self.name}] 进程错误: {error.name}")

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._append_log(f"[{self.name}] 已退出 code={exit_code} status={exit_status.name}")


class PCServiceWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1080, 720)

        self.config = self._load_config()
        self.pending_worker_start = False
        self.pending_worker_deadline_ts: float | None = None
        self.pending_worker_warmup_requested = False

        self.local_log = QPlainTextEdit()
        self.local_log.setReadOnly(True)
        self.worker_log = QPlainTextEdit()
        self.worker_log.setReadOnly(True)

        self.local_service = ServiceProcess("local_api", self, self.local_log)
        self.worker_service = ServiceProcess("worker", self, self.worker_log)

        self.local_status_label = QLabel("进程: 已停止 | 健康: 未知")
        self.worker_status_label = QLabel("进程: 已停止 | 在线: 未知")
        self.model_status_label = QLabel("模型状态: 未预热")
        self.local_status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.worker_status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.model_status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._init_ui()
        self._apply_config_to_inputs()

        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self._refresh_status)
        self.poll_timer.start(5000)

        self._refresh_status()

    def _init_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        page = QVBoxLayout(root)

        page.addWidget(self._build_toolbar())
        page.addWidget(self._build_config_panel())
        page.addWidget(self._build_service_panel())
        page.addWidget(self._build_logs_panel())

    def _build_toolbar(self) -> QWidget:
        box = QWidget()
        layout = QHBoxLayout(box)

        self.btn_start_all = QPushButton("一键启动")
        self.btn_stop_all = QPushButton("一键停止")
        self.btn_refresh = QPushButton("刷新状态")
        self.btn_self_check = QPushButton("连接自检")
        self.btn_save = QPushButton("保存配置")

        self.btn_start_all.clicked.connect(self.start_all)
        self.btn_stop_all.clicked.connect(self.stop_all)
        self.btn_refresh.clicked.connect(self._refresh_status)
        self.btn_self_check.clicked.connect(self.run_connection_self_check)
        self.btn_save.clicked.connect(self.save_config)

        layout.addWidget(self.btn_start_all)
        layout.addWidget(self.btn_stop_all)
        layout.addWidget(self.btn_refresh)
        layout.addWidget(self.btn_self_check)
        layout.addStretch(1)
        layout.addWidget(self.btn_save)
        return box

    def _build_config_panel(self) -> QWidget:
        group = QGroupBox("Worker 配置")
        form = QFormLayout(group)

        self.input_ws_url = QLineEdit()
        self.input_worker_key = QLineEdit()
        self.input_worker_key.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.input_local_intake = QLineEdit()
        self.input_local_asr = QLineEdit()
        self.input_local_timeout = QLineEdit()
        self.input_reconnect_base = QLineEdit()
        self.input_reconnect_max = QLineEdit()
        self.input_gateway_health = QLineEdit()
        self.input_model_keepalive = QCheckBox("开启")
        self.input_model_keepalive_interval = QLineEdit()
        self.btn_run_warmup = QPushButton("立即预热")
        self.btn_run_warmup.clicked.connect(self.run_model_warmup)

        form.addRow("VPS WS 地址", self.input_ws_url)
        form.addRow("Worker Key", self.input_worker_key)
        form.addRow("本地 Intake 地址", self.input_local_intake)
        form.addRow("本地 ASR+解析地址", self.input_local_asr)
        form.addRow("本地超时(秒)", self.input_local_timeout)
        form.addRow("重连基准(秒)", self.input_reconnect_base)
        form.addRow("重连上限(秒)", self.input_reconnect_max)
        form.addRow("Gateway 健康地址", self.input_gateway_health)
        form.addRow("模型常驻保活", self.input_model_keepalive)
        form.addRow("保活间隔(秒)", self.input_model_keepalive_interval)
        form.addRow("手动预热", self.btn_run_warmup)
        return group

    def _build_service_panel(self) -> QWidget:
        group = QGroupBox("服务控制")
        grid = QGridLayout(group)

        self.btn_start_local = QPushButton("启动 local_api")
        self.btn_stop_local = QPushButton("停止 local_api")
        self.btn_restart_local = QPushButton("重启 local_api")

        self.btn_start_worker = QPushButton("启动 worker")
        self.btn_stop_worker = QPushButton("停止 worker")
        self.btn_restart_worker = QPushButton("重启 worker")

        self.btn_start_local.clicked.connect(self.start_local_api)
        self.btn_stop_local.clicked.connect(self.stop_local_api)
        self.btn_restart_local.clicked.connect(lambda: self.restart_service("local"))

        self.btn_start_worker.clicked.connect(self.start_worker)
        self.btn_stop_worker.clicked.connect(self.stop_worker)
        self.btn_restart_worker.clicked.connect(lambda: self.restart_service("worker"))

        grid.addWidget(QLabel("local_api"), 0, 0)
        grid.addWidget(self.local_status_label, 0, 1, 1, 3)
        grid.addWidget(self.btn_start_local, 1, 1)
        grid.addWidget(self.btn_stop_local, 1, 2)
        grid.addWidget(self.btn_restart_local, 1, 3)

        grid.addWidget(QLabel("worker"), 2, 0)
        grid.addWidget(self.worker_status_label, 2, 1, 1, 3)
        grid.addWidget(self.btn_start_worker, 3, 1)
        grid.addWidget(self.btn_stop_worker, 3, 2)
        grid.addWidget(self.btn_restart_worker, 3, 3)

        grid.addWidget(QLabel("model"), 4, 0)
        grid.addWidget(self.model_status_label, 4, 1, 1, 3)
        return group

    def _build_logs_panel(self) -> QWidget:
        group = QGroupBox("日志")
        grid = QGridLayout(group)
        grid.addWidget(QLabel("local_api"), 0, 0)
        grid.addWidget(QLabel("worker"), 0, 1)
        grid.addWidget(self.local_log, 1, 0)
        grid.addWidget(self.worker_log, 1, 1)
        return group

    def _load_config(self) -> WorkerEnvConfig:
        if not CONFIG_PATH.exists():
            return WorkerEnvConfig()
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return WorkerEnvConfig()
            return WorkerEnvConfig.from_dict(data)
        except Exception:
            return WorkerEnvConfig()

    def _apply_config_to_inputs(self) -> None:
        self.input_ws_url.setText(self.config.vps_ws_url)
        self.input_worker_key.setText(self.config.worker_key)
        self.input_local_intake.setText(self.config.local_intake_url)
        self.input_local_asr.setText(self.config.local_asr_parse_url)
        self.input_local_timeout.setText(self.config.local_timeout_seconds)
        self.input_reconnect_base.setText(self.config.reconnect_base_seconds)
        self.input_reconnect_max.setText(self.config.reconnect_max_seconds)
        self.input_gateway_health.setText(self.config.gateway_health_url)
        self.input_model_keepalive.setChecked(self.config.model_keepalive_enabled)
        self.input_model_keepalive_interval.setText(self.config.model_keepalive_interval_seconds)

    def _collect_config_from_inputs(self) -> WorkerEnvConfig:
        return WorkerEnvConfig(
            vps_ws_url=self.input_ws_url.text().strip(),
            worker_key=self.input_worker_key.text().strip(),
            local_intake_url=self.input_local_intake.text().strip(),
            local_asr_parse_url=self.input_local_asr.text().strip(),
            local_timeout_seconds=self.input_local_timeout.text().strip(),
            reconnect_base_seconds=self.input_reconnect_base.text().strip(),
            reconnect_max_seconds=self.input_reconnect_max.text().strip(),
            gateway_health_url=self.input_gateway_health.text().strip(),
            model_keepalive_enabled=self.input_model_keepalive.isChecked(),
            model_keepalive_interval_seconds=self.input_model_keepalive_interval.text().strip(),
            worker_start_after_warmup=True,
        )

    def _validate_keepalive_interval(self, raw_value: str) -> tuple[int | None, str | None]:
        text = raw_value.strip()
        if not text:
            return None, "保活间隔不能为空。"
        try:
            value = int(text)
        except ValueError:
            return None, "保活间隔必须是整数。"
        if value < WARMUP_INTERVAL_MIN_SECONDS or value > WARMUP_INTERVAL_MAX_SECONDS:
            return None, f"保活间隔必须在 {WARMUP_INTERVAL_MIN_SECONDS}-{WARMUP_INTERVAL_MAX_SECONDS} 秒。"
        return value, None

    def save_config(self) -> None:
        candidate = self._collect_config_from_inputs()
        if not candidate.vps_ws_url or not candidate.worker_key:
            QMessageBox.warning(self, "配置无效", "VPS WS 地址和 Worker Key 不能为空。")
            return

        interval_seconds, interval_error = self._validate_keepalive_interval(candidate.model_keepalive_interval_seconds)
        if interval_error is not None:
            QMessageBox.warning(self, "配置无效", interval_error)
            return
        candidate.model_keepalive_interval_seconds = str(interval_seconds)

        self.config = candidate
        CONFIG_PATH.write_text(json.dumps(self.config.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        QMessageBox.information(self, "保存成功", f"配置已保存到:\n{CONFIG_PATH}")

    def start_all(self) -> None:
        self.start_local_api()
        self.start_worker()

    def stop_all(self) -> None:
        self.pending_worker_start = False
        self.pending_worker_warmup_requested = False
        self.pending_worker_deadline_ts = None
        self.stop_worker()
        self.stop_local_api()
        self._refresh_status()

    def restart_service(self, target: str) -> None:
        if target == "local":
            self.stop_local_api()
            self.start_local_api()
            return
        self.stop_worker()
        self.start_worker()

    def start_local_api(self) -> None:
        python_program = self._resolve_python_program()
        if not python_program:
            return
        try:
            self.local_service.start(
                program=python_program,
                args=[
                    "-m",
                    "uvicorn",
                    "service.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                    "--no-access-log",
                ],
                workdir=PROJECT_ROOT,
            )
        except Exception as exc:
            QMessageBox.critical(self, "启动 local_api 失败", str(exc))
        self._refresh_status()

    def stop_local_api(self) -> None:
        self.local_service.stop()
        self._refresh_status()

    def start_worker(self) -> None:
        if self.worker_service.is_running():
            self.worker_log.appendPlainText("worker 已在运行，无需重复启动。")
            return

        python_program = self._resolve_python_program()
        if not python_program:
            return

        candidate = self._collect_config_from_inputs()
        interval_seconds, interval_error = self._validate_keepalive_interval(candidate.model_keepalive_interval_seconds)
        if interval_error is not None:
            QMessageBox.warning(self, "启动 worker 失败", interval_error)
            return
        candidate.model_keepalive_interval_seconds = str(interval_seconds)
        self.config = candidate

        self.pending_worker_start = True
        self.pending_worker_warmup_requested = False
        self.pending_worker_deadline_ts = time.time() + WARMUP_STARTUP_TIMEOUT_SECONDS

        if not self.local_service.is_running():
            self.start_local_api()

        self.worker_log.appendPlainText(
            f"worker 将在模型预热完成后启动（超时 {WARMUP_STARTUP_TIMEOUT_SECONDS}s）。"
        )
        self._refresh_status()

    def _start_worker_process(self) -> None:
        python_program = self._resolve_python_program()
        if not python_program:
            return

        key_masked = self._mask_secret(self.config.worker_key)
        self.worker_log.appendPlainText(f"准备启动 worker: ws={self.config.vps_ws_url} key={key_masked}")
        env_vars = {
            "WORKER_VPS_WS_URL": self.config.vps_ws_url,
            "WORKER_KEY": self.config.worker_key,
            "WORKER_LOCAL_INTAKE_URL": self.config.local_intake_url,
            "WORKER_LOCAL_ASR_PARSE_URL": self.config.local_asr_parse_url,
            "WORKER_LOCAL_TIMEOUT_SECONDS": self.config.local_timeout_seconds,
            "WORKER_RECONNECT_BASE_SECONDS": self.config.reconnect_base_seconds,
            "WORKER_RECONNECT_MAX_SECONDS": self.config.reconnect_max_seconds,
        }
        try:
            self.worker_service.start(
                program=python_program,
                args=["-u", "service/worker/worker.py"],
                workdir=PROJECT_ROOT,
                env_vars=env_vars,
            )
            self.pending_worker_start = False
            self.pending_worker_warmup_requested = False
            self.pending_worker_deadline_ts = None
        except Exception as exc:
            self.pending_worker_start = False
            self.pending_worker_warmup_requested = False
            self.pending_worker_deadline_ts = None
            QMessageBox.critical(self, "启动 worker 失败", str(exc))

    def stop_worker(self) -> None:
        self.pending_worker_start = False
        self.pending_worker_warmup_requested = False
        self.pending_worker_deadline_ts = None
        self.worker_service.stop()
        self._refresh_status()

    def run_model_warmup(self) -> None:
        candidate = self._collect_config_from_inputs()
        interval_seconds, interval_error = self._validate_keepalive_interval(candidate.model_keepalive_interval_seconds)
        if interval_error is not None:
            QMessageBox.warning(self, "预热失败", interval_error)
            return
        candidate.model_keepalive_interval_seconds = str(interval_seconds)
        self.config = candidate

        if not self.local_service.is_running():
            self.start_local_api()
        if not self._is_http_ok(LOCAL_API_HEALTH_URL):
            QMessageBox.information(self, "提示", "local_api 尚未就绪，请稍后再点“立即预热”。")
            return

        ok, error = self._configure_and_trigger_warmup()
        if not ok:
            QMessageBox.warning(self, "预热失败", error or "请求 warmup 接口失败。")
            return
        self.worker_log.appendPlainText("已触发模型预热。")
        self._refresh_status()

    def _refresh_status(self) -> None:
        local_running = self.local_service.is_running()
        worker_running = self.worker_service.is_running()

        local_health = self._is_http_ok(LOCAL_API_HEALTH_URL)
        worker_online = self._gateway_worker_online(self.input_gateway_health.text().strip())
        warmup_status = self._fetch_warmup_status() if local_health else None

        self.local_status_label.setText(
            f"进程: {'运行中' if local_running else '已停止'} | 健康: {'正常' if local_health else '异常'}"
        )
        self.worker_status_label.setText(
            f"进程: {'运行中' if worker_running else '已停止'} | 在线: {'是' if worker_online else '否'}"
        )
        self._render_model_status(local_health, warmup_status)

        if self.pending_worker_start:
            self._progress_pending_worker_start(local_health, worker_running, warmup_status)

    def _progress_pending_worker_start(
        self,
        local_health: bool,
        worker_running: bool,
        warmup_status: dict[str, object] | None,
    ) -> None:
        if worker_running:
            self.pending_worker_start = False
            self.pending_worker_warmup_requested = False
            self.pending_worker_deadline_ts = None
            return

        if not local_health:
            return

        deadline = self.pending_worker_deadline_ts
        if deadline is not None and time.time() > deadline:
            self.pending_worker_start = False
            self.pending_worker_warmup_requested = False
            self.pending_worker_deadline_ts = None
            message = f"模型预热超过 {WARMUP_STARTUP_TIMEOUT_SECONDS}s，worker 未启动。请重试。"
            self.worker_log.appendPlainText(message)
            QMessageBox.warning(self, "预热超时", message)
            return

        if not self.pending_worker_warmup_requested:
            ok, error = self._configure_and_trigger_warmup()
            if not ok:
                self.pending_worker_start = False
                self.pending_worker_warmup_requested = False
                self.pending_worker_deadline_ts = None
                msg = error or "预热请求失败。"
                self.worker_log.appendPlainText(f"启动中止: {msg}")
                QMessageBox.warning(self, "启动 worker 失败", f"模型预热失败：{msg}")
                return
            self.pending_worker_warmup_requested = True
            self.worker_log.appendPlainText("模型预热已触发，等待 ready 后启动 worker。")
            return

        if not isinstance(warmup_status, dict):
            return
        status = str(warmup_status.get("status", "")).strip().lower()
        if status == "ready":
            self.worker_log.appendPlainText("模型预热完成，开始启动 worker。")
            self._start_worker_process()
            return
        if status == "error":
            self.pending_worker_start = False
            self.pending_worker_warmup_requested = False
            self.pending_worker_deadline_ts = None
            detail = str(warmup_status.get("lastError", "")).strip() or "未知错误"
            self.worker_log.appendPlainText(f"启动中止: 模型预热失败: {detail}")
            QMessageBox.warning(self, "启动 worker 失败", f"模型预热失败：{detail}")

    def _render_model_status(self, local_health: bool, warmup_status: dict[str, object] | None) -> None:
        if not local_health:
            self.model_status_label.setText("模型状态: local_api 离线")
            return
        if not isinstance(warmup_status, dict):
            self.model_status_label.setText("模型状态: 未知")
            return

        status = str(warmup_status.get("status", "")).strip().lower()
        display_map = {
            "idle": "未预热",
            "warming": "预热中",
            "ready": "已就绪",
            "error": "错误",
        }
        status_display = display_map.get(status, "未知")
        keepalive_enabled = bool(warmup_status.get("keepaliveEnabled"))
        interval_seconds = warmup_status.get("intervalSeconds")
        interval_text = str(interval_seconds) if interval_seconds is not None else "-"
        keepalive_text = "开" if keepalive_enabled else "关"
        text = f"模型状态: {status_display} | 保活: {keepalive_text}({interval_text}s)"

        if status == "error":
            detail = str(warmup_status.get("lastError", "")).strip()
            if detail:
                text = f"{text} | 原因: {detail}"
        self.model_status_label.setText(text)

    def _configure_and_trigger_warmup(self) -> tuple[bool, str | None]:
        interval_seconds, interval_error = self._validate_keepalive_interval(self.config.model_keepalive_interval_seconds)
        if interval_error is not None:
            return False, interval_error

        config_payload = {
            "keepaliveEnabled": self.config.model_keepalive_enabled,
            "intervalSeconds": interval_seconds,
        }
        status_code, payload, error = self._post_json(LOCAL_API_WARMUP_CONFIG_URL, config_payload, timeout=3.0)
        if status_code != 200:
            return False, error or f"/warmup/config failed ({status_code})"
        if not isinstance(payload, dict):
            return False, "/warmup/config returned invalid payload."

        status_code, payload, error = self._post_json(LOCAL_API_WARMUP_RUN_URL, {}, timeout=3.0)
        if status_code != 200:
            return False, error or f"/warmup/run failed ({status_code})"
        if not isinstance(payload, dict):
            return False, "/warmup/run returned invalid payload."

        started = bool(payload.get("started"))
        self.worker_log.appendPlainText(f"warmup/run 响应: started={'true' if started else 'false'}")
        return True, None

    def _is_http_ok(self, url: str) -> bool:
        if not url:
            return False
        try:
            with urlopen(url, timeout=0.8) as resp:
                status = int(getattr(resp, "status", 0))
                _ = resp.read()
                return status == 200
        except URLError:
            return False
        except Exception:
            return False

    def _gateway_worker_online(self, url: str) -> bool:
        if not url:
            return False
        try:
            with urlopen(url, timeout=1.0) as resp:
                if int(getattr(resp, "status", 0)) != 200:
                    return False
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
                return bool(payload.get("workerOnline"))
        except Exception:
            return False

    def _fetch_warmup_status(self) -> dict[str, object] | None:
        status, payload, _ = self._fetch_json(LOCAL_API_WARMUP_STATUS_URL, timeout=1.5)
        if status == 200 and isinstance(payload, dict):
            return payload
        return None

    def run_connection_self_check(self) -> None:
        cfg = self._collect_config_from_inputs()
        lines: list[str] = []

        ws_url = cfg.vps_ws_url.strip()
        ws_ok = ws_url.startswith("ws://") or ws_url.startswith("wss://")
        ws_path_ok = "/ws/worker" in ws_url
        lines.append(f"1) WS 地址: {'正常' if ws_ok and ws_path_ok else '异常'} ({ws_url or '未填写'})")

        local_ok = self._is_http_ok(LOCAL_API_HEALTH_URL)
        lines.append(f"2) 本地 local_api 健康: {'正常' if local_ok else '异常'} ({LOCAL_API_HEALTH_URL})")

        warmup_status = self._fetch_warmup_status() if local_ok else None
        if isinstance(warmup_status, dict):
            lines.append(f"3) 本地模型状态: {warmup_status.get('status', 'unknown')}")
        else:
            lines.append("3) 本地模型状态: 未知")

        gateway_status, gateway_payload, gateway_err = self._fetch_json(cfg.gateway_health_url.strip(), timeout=2.0)
        if gateway_status == 200 and isinstance(gateway_payload, dict):
            lines.append(f"4) Gateway 健康: 正常 ({cfg.gateway_health_url.strip()})")
            lines.append(f"5) Gateway 视角 workerOnline: {'是' if bool(gateway_payload.get('workerOnline')) else '否'}")
        else:
            reason = gateway_err or (f"HTTP {gateway_status}" if gateway_status else "无法连接")
            lines.append(f"4) Gateway 健康: 异常 ({reason})")
            lines.append("5) Gateway 视角 workerOnline: 未知")

        key_probe = self._probe_worker_key(cfg.gateway_health_url.strip(), cfg.worker_key.strip())
        lines.append(f"6) Worker Key 校验: {key_probe}")

        summary = "自检结论:\n\n" + "\n".join(lines)
        QMessageBox.information(self, "连接自检结果", summary)

    def _fetch_json(self, url: str, timeout: float = 1.5) -> tuple[int | None, dict[str, object] | None, str | None]:
        if not url:
            return None, None, "未填写 URL"
        req = Request(url, method="GET")
        try:
            with urlopen(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 0))
                body = resp.read().decode("utf-8", errors="replace")
                payload = json.loads(body) if body.strip() else {}
                if not isinstance(payload, dict):
                    return status, None, "响应不是 JSON 对象"
                return status, payload, None
        except HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace").strip()
            except Exception:
                detail = ""
            return int(getattr(exc, "code", 0)) or None, None, detail or str(exc)
        except URLError as exc:
            return None, None, str(exc.reason)
        except Exception as exc:
            return None, None, str(exc)

    def _post_json(
        self,
        url: str,
        payload: dict[str, object],
        timeout: float = 2.0,
    ) -> tuple[int | None, dict[str, object] | None, str | None]:
        if not url:
            return None, None, "未填写 URL"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = Request(
            url,
            method="POST",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 0))
                text = resp.read().decode("utf-8", errors="replace")
                obj = json.loads(text) if text.strip() else {}
                if not isinstance(obj, dict):
                    return status, None, "响应不是 JSON 对象"
                return status, obj, None
        except HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace").strip()
            except Exception:
                detail = ""
            return int(getattr(exc, "code", 0)) or None, None, detail or str(exc)
        except URLError as exc:
            return None, None, str(exc.reason)
        except Exception as exc:
            return None, None, str(exc)

    def _probe_worker_key(self, gateway_health_url: str, worker_key: str) -> str:
        if not gateway_health_url:
            return "异常（未填写 Gateway 健康检查地址）"
        if not worker_key:
            return "异常（未填写 Worker Key）"

        probe_url = self._build_worker_key_probe_url(gateway_health_url)
        if not probe_url:
            return "异常（Gateway 健康检查地址格式无效）"

        req = Request(probe_url, method="GET", headers={"X-Worker-Key": worker_key})
        try:
            with urlopen(req, timeout=2.0) as resp:
                _ = resp.read()
                status = int(getattr(resp, "status", 0))
                if status == 200:
                    return "通过（HTTP 200）"
                return f"待确认（HTTP {status}）"
        except HTTPError as exc:
            code = int(getattr(exc, "code", 0))
            if code == 401:
                return "失败（401，Worker Key 不匹配）"
            if code == 404:
                return "通过（鉴权通过，测试音频不存在返回 404 属于预期）"
            return f"待确认（HTTP {code}）"
        except URLError as exc:
            return f"异常（无法连接: {exc.reason}）"
        except Exception as exc:
            return f"异常（{exc}）"

    def _build_worker_key_probe_url(self, gateway_health_url: str) -> str | None:
        parsed = urlparse(gateway_health_url.strip())
        if not parsed.scheme or not parsed.netloc:
            return None
        return urlunparse((parsed.scheme, parsed.netloc, "/worker/audio/__key_probe__", "", "", ""))

    def _mask_secret(self, value: str) -> str:
        text = (value or "").strip()
        if len(text) <= 8:
            return "*" * len(text)
        return f"{text[:4]}...{text[-4:]}"

    def _resolve_python_program(self) -> str | None:
        env_python = os.getenv("SFSYS_PYTHON_BIN", "").strip()
        if env_python and Path(env_python).exists():
            return env_python

        venv_python = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
        if venv_python.exists():
            return str(venv_python)

        if not getattr(sys, "frozen", False):
            return sys.executable

        QMessageBox.critical(
            self,
            "缺少 Python 解释器",
            "未找到可用的 Python 解释器。\n请设置环境变量 SFSYS_PYTHON_BIN，或确保项目目录下存在 .venv\\Scripts\\python.exe。",
        )
        return None

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.stop_all()
        super().closeEvent(event)


def main() -> None:
    if not PROJECT_ROOT.exists():
        raise RuntimeError(f"Project root not found: {PROJECT_ROOT}")
    app = QApplication(sys.argv)
    window = PCServiceWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
