# task: PC 端本地 ASR（faster-whisper）最小闭环

## 1. 任务名称

本地离线音频转写能力（faster-whisper, CPU baseline）

---

## 2. 任务目标

实现一个本地服务能力，使其能够：

- 接收本地音频路径并执行离线转写
- 使用 `faster-whisper` 完成 ASR
- 输出可直接喂给现有 `parse-inventory-intake` 的文本
- 保证 `requestID` 全链路透传并原样回传

---

## 3. 任务背景

当前结构化解析链路已可用，但文本来源仍主要依赖人工输入。  
ASR 的目标是补齐“音频 -> 文本”这一层，优先打通本地最小闭环，而不是一次性覆盖实时流式与复杂音频工程能力。

---

## 4. 输入格式（ASR）

```json
{
  "requestID": "req_20260412_001",
  "currentTime": "2026-04-12T09:30:00+08:00",
  "audioPath": "C:/data/audio/intake_001.wav",
  "language": "auto"
}
```

### 字段说明

- `requestID`: 请求追踪 ID，必须在输出中原样回传
- `currentTime`: 调用时间（预留给后续链路对齐）
- `audioPath`: 本地音频文件路径
- `language`: 语言参数，默认 `auto`

---

## 5. 输出格式（ASR）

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

### 字段说明

- `requestID`: 必须与输入一致
- `text`: 最终转写文本
- `detectedLanguage`: 实际识别语言代码（如 `zh`, `en`）
- `segments`: 可选分段结果
- `durationMs`: 处理时长（毫秒）

---

## 6. 技术选型与默认参数

- 引擎：`faster-whisper`
- 默认模型：`small`
- 默认运行路径：CPU 优先
- GPU 路径：可选优化项（不作为 MVP 必选）
- 语言策略：自动检测并保持原语种输出，不做翻译

---

## 7. 功能要求

### 7.1 输入校验

- `audioPath` 必须存在且可读
- 音频格式不支持时返回明确错误
- `requestID` 为空时直接拒绝请求

### 7.2 输出一致性

- 输出必须包含 `requestID`
- 输出 `requestID` 必须与输入完全一致
- `text` 允许为空字符串，但必须可判定（如静音）

### 7.3 语言行为

- `language=auto` 时自动检测
- 若指定语言参数，按指定语言优先
- 不做翻译；仅做转写

### 7.4 与现有解析链路衔接

- ASR 输出 `text` 可直接作为 `parse-inventory-intake` 输入文本
- 两个阶段共享同一 `requestID`

---

## 8. 后端职责

- 加载并缓存 `faster-whisper` 模型
- 执行单文件离线转写
- 组织标准输出结构
- 处理异常并返回可诊断错误

---

## 9. 环境要求

- Windows PC 本地运行
- Python 虚拟环境（`venv`）
- `ffmpeg` 可用
- 依赖包含：`faster-whisper`（以及其运行依赖）

---

## 10. 非目标

本任务不包含：

- 实时流式 ASR
- 麦克风实时采集与 VAD 精细切分
- 降噪工程化
- VPS 中转与公网接入
- Flutter 端联调

---

## 11. 验收标准

满足以下条件视为任务完成：

1. 可成功加载 `faster-whisper small` 模型（CPU）
2. 本地音频文件可返回非空 `text`（普通语音样例）
3. 中/英/中英混合样例均可完成转写
4. 输出 `requestID` 与输入一致
5. 输出结构固定包含：
   - `requestID`
   - `text`
   - `detectedLanguage`
   - `segments`（可为空数组或省略）
   - `durationMs`
6. 异常路径返回明确错误（文件不存在、格式不支持、模型加载失败等）

---

## 12. 后续扩展预留

- 实时流式转写
- 麦克风采集 + 端点检测
- 长音频分段与并行处理
- GPU 推理优化与批处理策略
