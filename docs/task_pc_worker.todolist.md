# task_pc_worker.todolist.md

## A. 项目准备

- [x] 创建 worker 文件：service/worker/worker.py
- [x] 配置读取：VPS_WS_URL、WORKER_KEY、本地 intake URL
- [x] 安装 websockets/websocket-client 依赖

## B. 连接 VPS

- [x] 实现 WebSocket 连接 /ws/worker
- [x] 连接时携带 X-Worker-Key
- [x] 连接成功打印日志

## C. 接收任务

- [x] 接收 JSON 任务
- [x] 校验必要字段存在（requestId、text）
- [x] 打印 requestId 方便追踪

## D. 调用本地 intake 服务

- [x] POST 本地 /parse-inventory-intake（或你当前接口名）
- [x] 传入 intakeType/currentTime/text（以及可选 requestId）
- [x] 设置超时（例如 60s）
- [x] 得到 result

## E. 回传结果

- [x] 回传 requestId + userId + ok + result
- [x] 异常时回传 ok=false + error

## F. 可靠性

- [x] 断线自动重连（指数退避）
- [x] 心跳（可选）
- [x] 错误日志清晰可读

## G. 本地联调

- [x] 本地 intake 服务已启动
- [x] worker 启动并连接 VPS
- [x] VPS 推一个测试任务
- [x] worker 回包成功

## H. 完成判定

- [x] 单任务闭环跑通（VPS→PC→VPS）
- [x] 日志可定位 requestId
