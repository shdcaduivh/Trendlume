# 开发计划 - 005 - MiniMax 与智谱 LLM 接入

## 修改范围

- 后端：LLM 默认模型、首次启动预置、MiniMax 思考参数兼容。
- 前端：设置中心 LLM 厂商的 MiniMax 与智谱受控预设。
- 测试：默认值、预置配置、请求载荷和旧 Provider 回归。

## 明确不改项

- 不增加数据库字段、HTTP 路由、真实账户凭据或付费测试。
- 不实现厂商私有 Agent、流式 UI、工具调用、余额或价格估算。

## 风险与兼容策略

- 已初始化数据库不补写新 Provider，避免静默改变默认模型；用户从设置页主动创建。
- MiniMax-M3.1-Flash 不发送 `thinking.type=disabled`，避免官方定义的参数校验失败。
- 保留既有 OpenAI 兼容 Provider 的默认请求格式与错误脱敏行为。

## 回归目标

- 现有 LLM Provider 的连通性测试、结构化输出回退和调用审计保持可用。

## FP-1 Provider 配置与模型发现

### 服务：`/Users/a1/project/Trendlume/backend`

- [x] 先补失败用例，断言 MiniMax/智谱默认模型与首次启动预置的受控端点。
  - 完成条件：新厂商未实现时测试失败，且无需真实网络。
- [x] 新增默认模型和首次启动 Provider 预置。
  - 完成条件：全新初始化可见两项 LLM Provider，密钥仍为空且非默认。

### 服务：`/Users/a1/project/Trendlume/frontend`

- [x] 在设置页 LLM 厂商列表加入 MiniMax 与智谱预设。
  - 完成条件：选择预设会填入官方端点和默认模型，仍允许人工编辑模型 ID。

## FP-2 统一 LLM 调用适配

### 服务：`/Users/a1/project/Trendlume/backend`

- [x] 先补 MiniMax-M3.1-Flash 请求载荷失败用例。
  - 完成条件：用例断言不发送不兼容的禁用 thinking 参数。
- [x] 在通用 OpenAI 兼容客户端增加最小的 MiniMax 参数分支。
  - 完成条件：MiniMax 与智谱仍通过相同 `/chat/completions`、Bearer 鉴权及结构化输出回退调用。

## FP-3 调用日志与费用提示

### 服务：`/Users/a1/project/Trendlume/backend`

- [x] 回归调用审计用例。
  - 完成条件：新 Provider 的名称、模型和 usage 能进入既有脱敏日志；无 usage 时不伪造费用。

## 验证命令

- 后端：`uv run pytest ../tests/test_provider_manager.py ../tests/test_providers.py ../tests/test_prompt_registry_observability.py -q`
- 后端静态检查：`uv run ruff check src/providers/llm/defaults.py src/providers/llm/openai_client.py src/services/provider_bootstrap.py src/services/provider_manager.py`
- 前端：`npm run typecheck`
