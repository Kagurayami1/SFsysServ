# task: 本地模型单对象入库 JSON 解析能力

## 1. 任务名称

本地 Gemma 模型输入/输出 JSON 闭环实现  

---  

## 2. 任务目标

实现一个本地服务能力，使其能够：  

- 接收固定结构的输入 JSON  
- 调用本地 Ollama 中的 `gemma4:e2b`  
- 基于规则文档约束模型输出  
- 返回固定结构的单对象食材入库 JSON  
- 对输出进行后端校验和兜底处理  

---  

## 3. 任务背景

当前语音入库需求最终服务于“新增食材”的单对象表单页面。    
因此本阶段不追求多对象识别、不做 tag 识别、不接入 ASR，仅先完成模型结构化解析能力。  

当前调用方可以提供：  

- `intakeType`  
- `currentTime`  
- `text`  
- `requestID`  

因此模型可以在明确任务类型和时间基准的条件下完成结构化抽取。  

---  

## 4. 输入格式

模型运行时输入 JSON 约定如下：  

```json  
{  
  "intakeType": "inventory_intake",  
  "currentTime": "2026-04-12T09:30:00+08:00",  
  "text": "鸡胸肉两块，约500g，4月10日生产，保质期3天",
  "requestID": "req_001"
}

### 字段说明

#### `intakeType`

当前任务类型。  
本阶段固定使用：

inventory_intake

#### `currentTime`

当前调用时间，作为时间语义解析参考。

#### `text`

需要抽取的信息文本。

#### `requestID`

请求追踪 ID，用于端到端链路归属与结果回传。

* * *

5. 输出格式

-------

模型目标输出必须为以下结构：

{  
  "requestID": "",  
  "displayName": "",  
  "category": "OTHER",  
  "amountText": "",  
  "remark": "",  
  "prodAt": null,  
  "expireAt": null  
}

* * *

6. 输出字段说明

---------

### `displayName`

用于 UI 回填的展示名称。  
要求可读、自然，不做 taxonomy/tag 化。

### `category`

必须为以下枚举之一：

* `MEAT`
* `FISH`
* `VEG`
* `GRAIN`
* `SEASON`
* `DRUG`
* `OTHER`

### `amountText`

保留用户表达，不强制统一单位。

### `remark`

用于补充备注信息的总结提炼字段。  
若无可提炼内容，返回 `""`。

### `prodAt`

ISO 8601 时间字符串或 `null`

### `expireAt`

ISO 8601 时间字符串或 `null`

### `requestID`

必须与输入中的 `requestID` 完全一致。

* * *

7. 功能要求

-------

### 7.1 单对象约束

模型只允许输出一个对象，不允许输出数组。

### 7.2 固定字段约束

模型输出只能包含：

* `requestID`
* `displayName`
* `category`
* `amountText`
* `remark`
* `prodAt`
* `expireAt`

### 7.3 默认值策略

缺失字段按以下规则补齐：

* `requestID` -> 输入中的 `requestID`
* `displayName` -> `""`
* `category` -> `"OTHER"`
* `amountText` -> `""`
* `remark` -> `""`
* `prodAt` -> `null`
* `expireAt` -> `null`

### 7.4 时间解析策略

模型应基于输入中的 `currentTime` 解释相对或不完整日期表达。  
如果无法可靠确定，则返回 `null`，而不是强行猜测。

### 7.5 过期时间推导策略

当同时满足：

* `prodAt` 可确定
* 文本中明确给出保质期

则允许推导 `expireAt`。

若仅有购买时间或模糊描述，不能擅自等价为 `prodAt`。

### 7.6 displayName 兜底策略

当满足以下任一条件时，`displayName` 必须返回 `""`：

* 无法可靠识别主食材名称
* 输入文本与入库主题无关

禁止臆造或猜测 `displayName`。

### 7.7 Language consistency strategy

Model should detect language from input `text` and keep output language consistent:

* `displayName` follows input language
* `amountText` follows input language
* `remark` follows input language
* do not force translation to another language

* * *

8. 后端职责

-------

FastAPI 需要承担模型输出治理责任，而不是只做转发。

具体包括：

### 8.1 读取规则文件

从 `prompts/intake_agent.md` 读取长期规则，作为 system prompt 使用。

### 8.2 调用 Ollama

调用：

POST http://127.0.0.1:11434/api/chat

### 8.3 JSON 提取

从模型响应文本中提取最外层 JSON 对象。

### 8.4 Schema 校验

通过 Pydantic 对输出进行校验：

* 字段类型
* category 枚举
* 日期字段类型
* 缺省值兜底
* requestID 一致性（输出与输入一致）

### 8.5 输出净化

移除模型可能产生的额外字段。

* * *

9. 环境要求

-------

### 9.1 Ollama

本地安装并可运行。

### 9.2 模型

拉取：

gemma4:e2b

### 9.3 Python

建议使用 `venv` 虚拟环境。

### 9.4 依赖

至少包括：

* fastapi
* uvicorn
* requests
* pydantic

* * *

10. 非目标

-------

本任务不包含：

* ASR 录音与转写
* 图片识别
* 多食材批量解析
* tag 识别
* 菜谱推荐逻辑
* VPS 连接
* 公网 API 暴露
* Flutter 端 UI 接入

* * *

11. 验收标准

--------

满足以下条件即可认为本任务完成：

1. `ollama list` 可见 `gemma4:e2b`
2. Python 脚本可成功请求本地 Ollama
3. FastAPI 提供一个本地接口，例如：

POST /parse-inventory-intake

4. 输入以下请求体时：

{  
  "intakeType": "inventory_intake",  
  "currentTime": "2026-04-12T09:30:00+08:00",  
  "text": "光明纯牛奶一盒，250毫升，4月10号生产，保质期7天",
  "requestID": "req_001"
}

能够返回合法 JSON，且字段结构正确：

{  
  "requestID": "req_001",
  "displayName": "光明纯牛奶",  
  "category": "VEG",  
  "amountText": "250毫升",  
  "remark": "建议冷藏保存，尽快在保质期内使用",  
  "prodAt": "2026-04-10T00:00:00",  
  "expireAt": "2026-04-17T00:00:00"  
}

5. 若模型返回异常内容，后端可抛出明确错误，而不是静默失败
6. 若输入无法识别主品名或与入库主题无关，`displayName` 必须为 `""`

* * *

12. 后续扩展预留

----------

本任务完成后，后续阶段再逐步扩展：

* 接入本地或远端 ASR
* 增加静音结束录音逻辑
* VPS 中转
* Flutter 联调
* 入库持久化
* 更复杂的多轮纠错能力
