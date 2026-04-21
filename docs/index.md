# 本地智能冰箱模型接入开发文档索引

## 1. 项目当前目标（阶段切换）

当前项目进入“结构化解析已具备、ASR 最小闭环启动”的阶段。

已完成能力（已落地）：

- 本地 Ollama + `gemma4:e2b` 调用可用
- FastAPI 可完成 `parse-inventory-intake` 结构化解析
- 输出包含并回传 `requestID`
- 输出语言与输入语言保持一致（`displayName` / `amountText` / `remark`）

本阶段新增目标（文档与任务层）：

- 新增 PC 端离线 ASR 任务（`faster-whisper`）
- 明确 ASR 输入输出契约与边界
- 形成 ASR 独立 task/todolist，不与 intake task 混写
- 建立 `worklog.md` 作为按任务项追踪记录

---

## 2. 核心链路关系

目标链路如下：

`audio -> asr text -> parse-inventory-intake`

说明：

- ASR 负责从本地音频提取文本
- 结构化解析负责从文本提取单对象入库 JSON
- `requestID` 全链路透传并原样回传

---

## 3. 接口契约（文档级）

### 3.1 ASR 输入最小字段

- `requestID`
- `currentTime`
- `audioPath`（本地文件路径）
- `language`（默认 `auto`）

示例：

```json
{
  "requestID": "req_20260412_001",
  "currentTime": "2026-04-12T09:30:00+08:00",
  "audioPath": "C:/data/audio/intake_001.wav",
  "language": "auto"
}
```

### 3.2 ASR 输出最小字段

- `requestID`
- `text`
- `detectedLanguage`
- `segments`（可选）
- `durationMs`

示例：

```json
{
  "requestID": "req_20260412_001",
  "text": "光明纯牛奶一盒，250毫升，4月10号生产，保质期7天",
  "detectedLanguage": "zh",
  "segments": [
    {
      "start": 0.0,
      "end": 2.8,
      "text": "光明纯牛奶一盒，250毫升"
    }
  ],
  "durationMs": 2830
}
```

### 3.3 Intake 解析输入最小字段（现有）

- `intakeType`
- `currentTime`
- `text`
- `requestID`

### 3.4 Intake 解析输出最小字段（现有）

- `requestID`
- `displayName`
- `category`
- `amountText`
- `remark`
- `prodAt`
- `expireAt`

---

## 4. 约束与边界

ASR 约束：

- 默认选型：`faster-whisper`
- 默认模型：`small`
- 默认运行：CPU 优先（GPU 为可选加速路径）
- 语言策略：自动检测并保留原语种输出，不做翻译
- 输入来源：本地音频文件路径；不覆盖实时麦克风流

Intake 解析约束（补充）：

- 当无法识别主 `displayName` 或文本与入库主题不相关时，`displayName` 返回 `""`（禁止臆造）
- 新增 `remark` 字段：对补充说明进行总结提炼；无可提炼内容返回 `""`

本阶段不纳入：

- 实时流式 ASR
- VAD 精细切分与降噪工程化
- 远程 VPS 转发
- Flutter 正式联调
- 多对象批量解析

---

## 5. 建议目录结构（更新后）

```text
docs/
├─ index.md
├─ task_model_intake_json.md
├─ task_model_intake_json.todolist.md
├─ task_asr_faster_whisper_local.md
├─ task_asr_faster_whisper_local.todolist.md
└─ worklog.md

service/
├─ .venv/
├─ prompts/
│  └─ intake_agent.md
├─ main.py
├─ test_ollama.py
└─ requirements.txt
```

---

## 6. 当前任务入口

结构化解析任务（现有）：

- `task_model_intake_json.md`
- `task_model_intake_json.todolist.md`

ASR 任务（新增）：

- `task_asr_faster_whisper_local.md`
- `task_asr_faster_whisper_local.todolist.md`

执行记录（新增）：

- `worklog.md`

---

## 7. 里程碑（更新后）

### Milestone A

完成本地 Ollama + Gemma 环境准备

### Milestone B

完成最小 Python 测试脚本，确认模型可接收结构化输入并返回文本

### Milestone C

完成 FastAPI 接口，稳定输出单对象入库 JSON

### Milestone D

补充 prompt/agent 规则并提高 JSON 稳定性

### Milestone E（新增）

完成 PC 端本地 ASR 最小闭环（`faster-whisper small`, CPU 优先）

---

## 8. 备注

先把 ASR 文本层打通，再连接既有 `parse-inventory-intake`，可以降低联调复杂度。
`requestID` 作为全链路主键必须贯穿，不允许在任一阶段丢失或改写。
