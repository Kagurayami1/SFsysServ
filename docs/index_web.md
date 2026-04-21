# index_web.md — Web 网关（VPS）与 PC Worker 架构索引

## 1. 阶段目标

本阶段目标是建立“手机端可通过公网访问”的语音入库链路骨架，但仍保持计算在 PC：

- 手机仅连接 VPS（公网入口）
- VPS 负责：鉴权  路由  转发  回包
- PC 负责：ASR 与 Gemma intake JSON 推理（重计算）

当前阶段不追求注册系统与复杂权限，采用：

- 预置 4 个账号（admin 用户）
- 登录获取 token
- 单账号单会话（新登录踢旧登录）
- 简单限流（防误触发防刷）

---

## 2. 总体架构（方案 2）

### 2.1 连接关系

- 手机 → VPS：HTTPS API（后续可加 TLS，阶段内先 HTTP 也可）
- PC Worker → VPS：WebSocket 长连接（VPS 主动推任务给 PC）

### 2.2 数据流

1) 手机登录（VPS 校验预置账号）→ 返回 token  
2) 手机发起 intake 请求（带 token + requestId）→ VPS 校验 + 限流  
3) VPS 将任务转发给在线 PC worker（WebSocket）  
4) PC worker 调本地 ASR  intake JSON（FastAPIOllama）  
5) PC worker 回传 result（带 requestId）→ VPS  
6) VPS 将结果返回给手机（同步等待或异步回调，阶段内先同步等待）

---

## 3. 为什么要 token + 单会话

### 3.1 预置账号替代注册

为了降低实现复杂度，不开放注册入口，直接在 DB 预置 4 个账号。

### 3.2 单会话策略

同一账号只允许一个“活跃会话”，以减少“多人共享一个账号”的情况：

- 新设备登录会使旧设备 token 失效（被踢下线）
- VPS 在每次请求时校验 token 的 sessionId 是否仍然是该用户当前 active_session_id

---

## 4. requestId 的职责

### 4.1 必要性

即使手机端“收到回复前禁用录音按钮”，仍建议保留 requestId：

- 便于日志追踪
- 便于超时重试
- 便于未来改成异步回调
- 便于 VPS 多 worker乱序回包

### 4.2 约定

- requestId 由客户端生成（或 VPS 生成也可，但建议客户端生成）
- 全链路原样回传

---

## 5. 简单限流（你选择的 B）

### 5.1 目标

防止以下情况拖垮 PC 或造成体验问题：

- 用户误触连续提交
- 客户端 bug 导致重试风暴
- 外部扫描接口造成无意义请求

### 5.2 最小策略（建议）

以 userId 为粒度的轻量限流（无需复杂中间件）：

- login：每分钟最多 N 次（例如 10）
- intake：每 10 秒最多 1 次（你交互本来就禁用按钮，这里只是保护后端）
- 超出返回 429 Too Many Requests

实现可先用内存字典（VPS 单实例），后续需要再换 Redis。

---

## 6. 服务边界

### 6.1 VPS 网关必须做

- 预置账号校验（无注册）
- token 签发（JWT 或自定义 session token）
- 单会话管理（active_session_id）
- intake 鉴权、限流、转发
- wsworker 接入（worker 鉴权）
- requestId ↔ pending 映射（等待 worker 回包）

### 6.2 PC worker 必须做

- 主动连接 VPS wsworker（带 worker key 或 worker token）
- 收到任务后调用本地服务：
  - 本地 ASR（当前可先跳过，直接使用 text）
  - 本地 intake JSON 解析服务（你已完成）
- 回传结果（requestId + result）

### 6.3 PC 本地服务不需要做

- 用户账号系统
- 公网鉴权入口
- DB 存储用户会话

---

## 7. 接口草案（最小集合）

### 7.1 VPS：登录

POST login

- 输入：username, password
- 输出：accessToken, expiresIn

### 7.2 VPS：发起 intake

POST intake

- Header：Authorization Bearer accessToken
- Body：requestId, intakeType, currentTime, text
- 输出：requestId, result(单对象 intake JSON)

### 7.3 VPS：worker 长连接

WS wsworker

- Header：X-Worker-Key key（或 Authorization）
- 下行：任务 JSON
- 上行：结果 JSON（包含 requestId）

---

## 8. 风险与注意事项（阶段内最小处理）

- VPS 对外端口建议最终只暴露 443（后续用 NginxCaddy 反代）
- 第一版可以先用 HTTP8080 跑通，再上 HTTPS
- PC worker 必须有自动重连与心跳机制（断线重连）
- intake 必须有 timeout（防止 worker 不回包导致手机一直卡住）

---

## 9. 当前任务拆分

- PC 端任务：实现 worker（连接 VPS、转发到本地 intake 服务、回包）
- VPS 端任务：实现网关（预置账号、登录、token、单会话、限流、转发）

对应文档：

- task_pc_worker.md  task_pc_worker.todolist.md
- task_vps_gateway.md  task_vps_gateway.todolist.md



## 10.文档规范

首先完成PC端开发

采用的具体方法和后续建议写进worklog.md便于追踪 

---

## 11. 当前测试环境连接信息（2026-04-13）

- VPS 公网 IP：`154.21.88.68`
- Gateway URL（HTTP）：`http://154.21.88.68:9000`
- Worker WS：`ws://154.21.88.68:9000/ws/worker`
- 当前测试 `WORKER_KEY`：`6908b88b1f2e169234ad141c56befd0a060f43c1475ca0cb`
- VPS 环境文件位置：`/opt/SFsysServ/.env.gateway`

说明：
- 此 key 为当前测试环境有效值，后续如轮换需同步更新文档与运行环境。
- 目前为 IP + HTTP 验证阶段，未启用域名与 HTTPS。
