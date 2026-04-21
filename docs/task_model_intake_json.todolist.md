---

# `task_model_intake_json.todolist.md`

```md

# todolist: 本地模型单对象入库 JSON 解析能力

## 状态说明

- [ ] 未开始

- [~] 进行中

- [x] 已完成

---

## A. 环境准备

- [ ] 确认本机已安装 Ollama
- [ ] 确认 `ollama --version` 可用
- [ ] 完成 `gemma4:e2b` 模型拉取
- [ ] 使用 `ollama list` 确认模型存在
- [ ] 浏览器访问 `http://127.0.0.1:11434` 确认 Ollama 服务在线

---

## B. Python 项目初始化

- [ ] 创建服务目录
- [ ] 创建 `.venv`
- [ ] 激活虚拟环境
- [ ] 安装基础依赖：
  - [ ] fastapi
  - [ ] uvicorn
  - [ ] requests
  - [ ] pydantic
- [ ] 生成 `requirements.txt`

---

## C. 文档与 prompt 文件

- [ ] 创建 `prompts/` 目录
- [ ] 创建 `prompts/intake_agent.md`
- [ ] 在 `intake_agent.md` 中写入以下规则：
  - [ ] 当前任务为 `inventory_intake`
  - [ ] 只输出单对象 JSON
  - [ ] 固定输出字段
  - [ ] category 枚举约束
  - [ ] 时间解析基于 `currentTime`
  - [ ] 输出必须包含并回传输入的 `requestID`
  - [ ] 输出语言与输入语言保持一致（displayName/amountText/remark）
  - [ ] 无法识别主 displayName 或与入库主题无关时，displayName 必须返回空字符串
  - [ ] 新增 `remark` 字段，备注可提炼时输出总结，无内容返回空字符串
  - [ ] 不确定时返回空字符串或 null
  - [ ] 不输出 markdown 和解释文本

---

## D. Ollama 最小连通性测试

- [ ] 编写 `test_ollama.py`
- [ ] 使用 `/api/tags` 测试本地模型列表
- [ ] 使用 `/api/chat` 测试最小请求
- [ ] 验证可向模型传入结构化 JSON 字符串
- [ ] 验证模型可以返回文本结果

---

## E. FastAPI 最小接口

- [ ] 创建 `main.py`
- [ ] 定义输入 Pydantic 模型：
  - [ ] intakeType
  - [ ] currentTime
  - [ ] text
  - [ ] requestID
- [ ] 定义输出 Pydantic 模型：
  - [ ] requestID
  - [ ] displayName
  - [ ] category
  - [ ] amountText
  - [ ] remark
  - [ ] prodAt
  - [ ] expireAt
- [ ] 创建接口：
  - [ ] `POST /parse-inventory-intake`

---

## F. 模型调用逻辑

- [ ] 在服务启动时读取 `prompts/intake_agent.md`
- [ ] 将规则作为 system prompt 注入
- [ ] 将运行时 JSON 作为 user message 注入
- [ ] 请求 Ollama `/api/chat`
- [ ] 获取模型响应文本

---

## G. JSON 提取与校验

- [ ] 实现从模型文本中提取最外层 JSON 的逻辑
- [ ] 使用 `json.loads()` 解析
- [ ] 使用 Pydantic 校验结构
- [ ] requestID 与输入保持一致（不信任模型原样输出）
- [ ] 非法 `category` 兜底为 `OTHER`
- [ ] 缺失字段补默认值
- [ ] 多余字段丢弃
- [ ] 日期字段不合法时处理为 `null` 或返回错误

---

## H. 本地运行测试

- [ ] 启动 FastAPI：
  - [ ] `uvicorn main:app --host 0.0.0.0 --port 8000 --reload`
- [ ] 打开 `http://127.0.0.1:8000/docs`
- [ ] 在 Swagger 页面测试接口
- [ ] 使用示例输入完成一次成功调用
- [ ] 使用异常输入测试失败路径

---

## I. 基础测试样例

- [ ] 样例 1：明确名称 + 明确数量 + 明确生产日期 + 保质期
- [ ] 样例 2：只有名称和数量
- [ ] 样例 3：只有名称，没有数量和日期
- [ ] 样例 4：存在相对时间表达，依赖 `currentTime`
- [ ] 样例 5：文本中出现多个食材，确认只取一个主对象
- [ ] 样例 6：模型返回非纯 JSON，验证后端是否能正确提取
- [ ] 样例 7：存在补充描述时，`remark` 输出提炼内容
- [ ] 样例 8：无法识别主品名或文本无关时，`displayName` 返回 `""`

---

## J. 完成判定

- [ ] 本地模型可调用
- [ ] FastAPI 接口可访问
- [ ] 能稳定输出单对象入库 JSON
- [ ] 结构校验与错误处理可用
- [ ] 文档更新完成

---

## K. 暂缓项

以下内容明确不在本任务中实施：

- [ ] ASR
- [ ] 录音与静音检测
- [ ] VPS 转发
- [ ] Flutter 前端接入
- [ ] tag 识别
- [ ] recipe 模块联动
- [ ] 图片输入
