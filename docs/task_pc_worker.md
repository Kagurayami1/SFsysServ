# task_pc_worker.md — PC Worker（Windows）连接 VPS 并执行推理

## 1. 目标

实现一个常驻 worker 程序，在 Windows PC 上运行：

- 主动连接 VPS 的 WebSocket：/ws/worker
- 接收 VPS 推送的 intake 任务
- 调用本地 intake JSON 服务（你已完成的 FastAPI）
- 回传结果给 VPS（带 requestId）

本任务不实现：

- 注册/登录
- token 校验
- VPS 网关逻辑

---

## 2. 输入输出

### 2.1 Worker 收到的任务（来自 VPS）

包含：

- requestId
- userId（由 VPS 注入，worker 不做鉴权）
- intakeType
- currentTime
- text

### 2.2 Worker 回传的结果（给 VPS）

- requestId
- userId
- ok
- result（单对象 intake JSON）或 error

---

## 3. Worker 必须具备的能力

- 自动重连（断线后重连）
- 心跳（可选，但推荐）
- 超时保护（本地服务调用超时）
- 日志打印（便于定位 requestId）

---

## 4. 本地依赖

- 复用现有 .venv
- 新增依赖（预估）：
  - websockets 或 websocket-client
  - requests（你已有）

---

## 5. 验收标准

- worker 可成功连接 VPS（能看到“connected”日志）
- VPS 能推送一个测试任务到 worker
- worker 能调用本地 intake 接口并拿到 result
- worker 能回传结果，手机端（或 curl）能得到最终响应
