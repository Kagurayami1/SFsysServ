# todolist: PC 端本地 ASR（faster-whisper）最小闭环

## 状态说明

- [ ] 未开始
- [~] 进行中
- [x] 已完成

---

## A. 环境准备（ffmpeg、依赖、模型）

- [x] 确认 `ffmpeg -version` 可用
- [x] 确认 Python 虚拟环境可用
- [x] 安装 `faster-whisper` 及依赖
- [x] 首次拉取并缓存 `small` 模型
- [ ] 记录模型缓存路径与容量占用

交付物：

- [x] 环境检查记录（命令输出）
- [x] 依赖清单更新记录

---

## B. 最小转写脚本（单文件输入输出）

- [x] 创建最小脚本（输入 `audioPath`，输出 `text`）
- [x] 支持 `language=auto` 默认行为
- [x] 输出 `detectedLanguage`
- [x] 输出可选 `segments`
- [x] 输出 `durationMs`
- [x] 透传并回传 `requestID`

交付物：

- [x] 可运行脚本
- [x] 示例输入/输出记录

---

## C. FastAPI 接口（Schema + 错误码）

- [x] 定义 ASR 输入模型：`requestID/currentTime/audioPath/language`
- [x] 定义 ASR 输出模型：`requestID/text/detectedLanguage/segments?/durationMs`
- [x] 新增接口（示例：`POST /asr/transcribe-local`）
- [x] 文件不存在错误码定义
- [x] 不支持格式错误码定义
- [x] 模型加载失败错误码定义

交付物：

- [x] Swagger 可见接口与示例
- [x] 错误路径响应示例

---

## D. 与现有解析链路联调

- [x] 打通 `audio -> asr text -> parse-inventory-intake`
- [ ] 确认同一个 `requestID` 贯穿两阶段
- [ ] 验证 ASR 输出文本可直接喂给现有 parser
- [ ] 记录 1 条完整链路样例

交付物：

- [ ] 端到端请求/响应样例
- [ ] requestID 一致性验证记录

---

## E. 样例与回归

- [ ] 中文样例音频
- [ ] 英文样例音频
- [ ] 中英混合样例音频
- [ ] 短音频（<= 2 秒）样例
- [ ] 含静音片段样例
- [ ] 不支持格式样例（失败路径）

交付物：

- [ ] 样例结果表（通过/失败）
- [ ] 回归记录更新时间

---

## F. 风险项与观测

- [ ] CPU 时延基线记录（冷启动/热启动）
- [ ] 模型加载时间记录
- [ ] 内存占用观察记录
- [ ] 失败重试策略初稿
- [ ] 日志字段最小集合定义（含 requestID）

交付物：

- [ ] 风险清单
- [ ] 优化候选项列表

---

## G. 完成判定

- [ ] 本地 ASR 可稳定输出文本
- [ ] 输出结构符合约定
- [ ] requestID 贯穿无丢失
- [ ] 能与现有解析链路联调
- [ ] 文档与 worklog 已同步更新
