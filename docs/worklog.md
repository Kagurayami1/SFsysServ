# worklog

> 记录粒度：按任务项逐条记录（TaskID 级）

## 模板

```md
### Log Entry

- DateTime:
- TaskID:
- Change/Action:
- Result:
- Evidence:
- Risk/Blocker:
- Next Step:
```

---

## Entries

### Log Entry

- DateTime: 2026-04-12 23:10 +08:00
- TaskID: ASR-PLAN-001
- Change/Action: ASR 方案定稿，确定 `faster-whisper small`、CPU 优先、`language=auto` 默认策略。
- Result: 形成可执行的 ASR 文档扩展基线，避免与现有 intake 任务耦合。
- Evidence: 方案条目已写入 `docs/index.md` 的“约束与边界”。
- Risk/Blocker: CPU 在长音频上的时延可能偏高，需要后续量化基线。
- Next Step: 新建 ASR task 与 ASR todolist，并明确验收口径。

### Log Entry

- DateTime: 2026-04-12 23:15 +08:00
- TaskID: DOC-PLAN-002
- Change/Action: 文档改版计划冻结，范围为 `index + ASR task + ASR todolist + worklog`。
- Result: 文档入口和职责拆分确定，后续实现可按独立任务推进。
- Evidence: 新增 `docs/task_asr_faster_whisper_local.md`、`docs/task_asr_faster_whisper_local.todolist.md`、`docs/worklog.md`。
- Risk/Blocker: 如后续需要实时流式 ASR，需新增独立 task，不建议在当前文档内扩写。
- Next Step: 执行术语一致性检查（`requestID/language/detectedLanguage`）并补充交叉引用。

### Log Entry

- DateTime: 2026-04-12 23:40 +08:00
- TaskID: ASR-CODE-003
- Change/Action: 在 `service/main.py` 实现 `POST /asr/transcribe-local` 与 `POST /asr/transcribe-and-parse-intake`。
- Result: 本地音频转写与现有 intake 解析链路联调入口已具备。
- Evidence: 新增 ASR 输入/输出模型、模型懒加载、错误码与 requestID 透传逻辑。
- Risk/Blocker: 当前环境尚未安装 `faster-whisper`，未完成真实音频转写实测。
- Next Step: 安装依赖并使用样例音频执行端到端验证。

### Log Entry

- DateTime: 2026-04-12 23:42 +08:00
- TaskID: ASR-CODE-004
- Change/Action: 新增 `service/test_asr_local.py`，并更新 `service/requirements.txt` 增加 `faster-whisper`。
- Result: 提供单文件 ASR 最小测试脚本与依赖声明，便于后续回归。
- Evidence: 可通过 `python service/test_asr_local.py --audio-path <path>` 调用本地转写逻辑。
- Risk/Blocker: 模型首次加载会下载权重，冷启动耗时可能较高。
- Next Step: 准备中/英/混合样例音频，记录冷启动与热启动延迟。

### Log Entry

- DateTime: 2026-04-12 23:50 +08:00
- TaskID: ASR-ENV-005
- Change/Action: 执行 `pip install -r service/requirements.txt`，完成 `faster-whisper` 及运行依赖安装。
- Result: ASR 运行依赖已具备，接口不再因缺包报错。
- Evidence: `python -c "import faster_whisper"` 成功。
- Risk/Blocker: 尚未使用真实样例音频完成端到端转写验证。
- Next Step: 使用本地音频样本执行 `/asr/transcribe-local` 并记录 `durationMs` 基线。

### Log Entry

- DateTime: 2026-04-13 00:02 +08:00
- TaskID: ASR-TEST-006
- Change/Action: 生成 1 秒本地 wav 测试音频并调用 ASR 转写逻辑做端到端验证。
- Result: 转写成功返回结构化输出（含 `requestID/text/detectedLanguage/segments/durationMs`）。
- Evidence: 返回示例为 `requestID=req_asr_smoke, text='You', detectedLanguage='en', durationMs=8003`。
- Risk/Blocker: 首次模型下载时间较长，未配置 `HF_TOKEN` 时下载速率受限。
- Next Step: 用真实中文/英文/混合语音样例补齐回归基线。

### Log Entry

- DateTime: 2026-04-13 17:40 +08:00
- TaskID: WEB-WORKER-007
- Change/Action: 实现 `service/worker/worker.py`，支持 WS 接入 VPS、接收任务、调用本地 intake、回传结果。
- Result: PC worker 最小闭环能力已具备，含自动重连、requestId 日志、调用超时处理。
- Evidence: 代码已新增，字段协议为 `requestId/userId/ok/result|error`。
- Risk/Blocker: 真实公网环境下尚未验证网络抖动场景的稳定性。
- Next Step: 与 VPS 网关在同一链路执行端到端长连接压测。

### Log Entry

- DateTime: 2026-04-13 17:46 +08:00
- TaskID: WEB-GATEWAY-008
- Change/Action: 实现 `service/gateway/main.py`，包含 `/login`、`/intake`、`/ws/worker`、JWT+sessionId 单会话、限流、pending 映射。
- Result: 网关可完成登录鉴权、worker 转发、同步等待回包（60s）和异常码返回（401/429/503/504）。
- Evidence: 本地 TestClient 验证通过：旧 token 失效、worker 在线成功回包、限流生效、worker 离线返回 503。
- Risk/Blocker: 当前为单实例内存态限流与 pending，重启后状态不保留。
- Next Step: 部署到 VPS 后补齐 HTTPS 反代和运行监控。

### Log Entry

- DateTime: 2026-04-13 20:20 +08:00
- TaskID: WEB-AUDIO-009
- Change/Action: 扩展网关 `/intake` 支持 `multipart/form-data`（text/audio 二选一），新增 `/worker/audio/{requestId}` 内部下载端点与上传临时文件清理策略。
- Result: 网关可接收手机音频上传并向 worker 下发 `audioUrl`，请求结束后自动删除临时文件。
- Evidence: `service/gateway/main.py` 已增加音频格式与大小限制（wav/m4a/mp3, <=20MB）及 422/413/415 校验。
- Risk/Blocker: 当前下载鉴权复用 `X-Worker-Key`，后续可升级为一次性短时 token。
- Next Step: 在公网环境补齐 TLS 与 key 轮换策略。

### Log Entry

- DateTime: 2026-04-13 20:28 +08:00
- TaskID: WEB-AUDIO-010
- Change/Action: 扩展 `service/worker/worker.py` 支持 `audioUrl` 任务：下载音频 -> 本地 `asr/transcribe-and-parse-intake` -> 回传 `intake` 结果。
- Result: worker 同时支持文本任务和音频任务，回包协议保持统一。
- Evidence: 新增本地音频时长兜底检查（默认 <=120s）与临时文件清理。
- Risk/Blocker: 音频时长探测依赖容器元数据，极端坏文件可能探测失败。
- Next Step: 追加坏音频样例与超长音频样例回归。

### Log Entry

- DateTime: 2026-04-13 20:31 +08:00
- TaskID: WEB-TEST-011
- Change/Action: 新增一键全通路测试脚本 `service/test_e2e_audio_gateway.py`，使用 `C:\\Users\\kagur\\Desktop\\DataMining\\wavtest.wav` 执行真实链路测试。
- Result: E2E 路径通过：客户端 -> VPS -> worker -> 本地 ASR+parse -> VPS 回包。
- Evidence: 输出 `E2E audio path test passed`，并校验 `requestId` 一致与网关临时文件清理成功。
- Risk/Blocker: 当前脚本通过本机进程启动三服务，未覆盖公网网络抖动。
- Next Step: 在 VPS + 远端 PC 实际网络环境复测并记录时延分布。

### Log Entry

- DateTime: 2026-04-13 20:00 +08:00
- TaskID: WEB-DEPLOY-012
- Change/Action: 完成 Debian VPS 网关部署（`systemd` 常驻 `sfsys-gateway`），公网监听 `0.0.0.0:9000`，并确认与既有代理端口 `19657` 共存。
- Result: `/health` 与 `/login` 公网可用，`xray` 代理服务未受影响。
- Evidence: VPS `ss -lntp` 同时存在 `19657(xray)` 与 `9000(uvicorn)`；`/opt/SFsysServ/.env.gateway` 已写入网关运行配置。
- Risk/Blocker: 当前处于 IP + HTTP 阶段，尚未接入域名与 HTTPS；`WORKER_KEY` 需要团队统一保管与轮换。
- Next Step: 本机 worker 连接公网 VPS 并执行 `/intake` 实链路验证；后续补 TLS 与密钥轮换策略。

### Log Entry

- DateTime: 2026-04-13 20:12 +08:00
- TaskID: WEB-OPS-013
- Change/Action: 将测试环境连接信息与 `WORKER_KEY` 写入 `docs/index_web.md`，并完成本机 worker 连接公网 VPS 的实链路验证。
- Result: VPS `/health` 显示 `workerOnline=true`，公网 `/login + /intake` 调用成功返回 `ok=true`（结果结构含 `remark` 字段）。
- Evidence: 文档新增 “11. 当前测试环境连接信息（2026-04-13）”；请求示例 `requestId=req_remote_text_1776082159` 回包成功。
- Risk/Blocker: 结构化结果当前仍可能为空对象（模型抽取稳定性问题），不属于网关链路可用性阻断。
- Next Step: 收敛 prompt 与样例集，针对 `displayName` 空返回问题做专项调优；完成域名 HTTPS 上线与 key 轮换。
### Log Entry

- DateTime: 2026-04-14 14:20 +08:00
- TaskID: WEB-WARMUP-014
- Change/Action: 在 `service/main.py` 新增 WarmupManager 与 `/warmup/status`、`/warmup/config`、`/warmup/run` 接口，支持 ASR+LLM 预热和可配置保活心跳。
- Result: 本地模型具备 `idle/warming/ready/error` 状态机；可通过 `keepaliveEnabled + intervalSeconds(300-3600)` 控制 20 分钟默认保活策略。
- Evidence: 新增 `service/test_warmup_api.py` 覆盖边界校验（422）、`/warmup/run` 幂等、状态字段完整性与流转验证。
- Risk/Blocker: 保活为进程内线程，若 local_api 进程重启会重新进入冷启动，需要由 PC 控制台重新触发预热。
- Next Step: 在 PC 端执行“预热完成后再启动 worker”编排，完成冷启动 timeout 的首单治理闭环。
