# task_vps_gateway.todolist.md

## A. 环境准备（Debian）

- [ ] 安装 Python3 / venv
- [ ] 创建网关项目目录与虚拟环境
- [x] 安装 FastAPI / Uvicorn
- [x] 选择数据库：SQLite（第一版）

## B. 数据库与预置账号

- [x] 建 users 表（username, password_hash, role, active_session_id）
- [x] 预置 4 个 admin 用户（手动写入即可）
- [x] 校验密码哈希策略（bcrypt/argon2 任选其一，第一版也可简化）

## C. /login

- [x] 接口校验 username/password
- [x] 登录成功生成 sessionId
- [x] 写入 active_session_id（踢掉旧会话）
- [x] 签发 token（带 userId, sessionId, exp）

## D. token 校验中间件

- [x] 解析 Authorization: Bearer
- [x] 验证签名与 exp
- [x] 校验 sessionId == active_session_id

## E. 简单限流（B）

- [x] /login 限流（按 username 或 IP）
- [x] /intake 限流（按 userId）
- [x] 超出返回 429

## F. /ws/worker

- [x] worker 鉴权（X-Worker-Key）
- [x] 维持 worker 在线状态
- [x] 接收 worker 回包并按 requestId 唤醒 pending

## G. /intake 转发

- [x] 校验 token
- [x] 若 worker 离线返回 503
- [x] 建立 pending（requestId->future）
- [x] 推任务给 worker
- [x] 等待回包或超时（504）

## H. 联调验收

- [x] worker 在线：/intake 能拿到结果
- [x] worker 离线：/intake 返回 503
- [x] 单会话：新登录踢旧 token
- [x] 限流：短时间多次 intake 返回 429

## I. 完成判定

- [x] 网关跑通最小闭环
- [x] 文档更新完成
