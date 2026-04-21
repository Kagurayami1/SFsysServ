# task_vps_gateway.md — VPS 网关（Debian）鉴权 + 单会话 + 限流 + 转发

## 1. 目标

在 Debian VPS 上实现一个轻量网关服务：

- 预置 4 个账号（不提供注册接口）
- 提供 /login：校验账号密码，签发 accessToken
- 单会话：新登录使旧 token 失效（active_session_id）
- /intake：校验 token + 限流 + 转发给 PC worker 并等待回包
- /ws/worker：允许 PC worker 长连接接入，并转发任务、接收结果

本任务强调“轻量”，不在 VPS 上跑 ASR/LLM。

---

## 2. 关键设计

### 2.1 账号策略

- DB 预置 4 个 admin 用户
- 仅支持 /login
- 不支持 /register

### 2.2 Token 策略（建议）

- token 中包含：userId + sessionId + exp
- 每次 /intake 校验 token 签名与过期时间
- 同时校验 sessionId == DB 当前 active_session_id

### 2.3 简单限流（B）

- /login：每分钟最多 N 次
- /intake：每 10 秒最多 1 次（按 userId）
- 超出返回 429

### 2.4 转发策略

- worker 通过 /ws/worker 保持在线
- /intake 收到后将任务推给 worker
- 以 requestId 建立 pending 等待映射
- worker 回包后唤醒 pending 并返回给手机
- 超时返回 504

---

## 3. 验收标准

- VPS 网关可运行并提供 /docs
- /login 可对预置账号签发 token
- 同一账号新登录后旧 token 无法再调用 /intake（单会话生效）
- /intake 有限流：短时间多次请求返回 429
- PC worker 在线时 /intake 能得到结果
- PC worker 离线时 /intake 返回 503
