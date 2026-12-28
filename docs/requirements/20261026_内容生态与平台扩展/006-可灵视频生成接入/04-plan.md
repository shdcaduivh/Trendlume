# 开发计划 - 006 - 可灵视频生成接入

## 修改范围

- 后端：新增可灵异步视频 Provider、接入 Provider 管理器与连接诊断。
- 前端：设置中心增加可灵视频预设与模型/区域/时长配置。
- 测试：请求契约、任务轮询、重复指纹查询、错误分类和 Provider 管理器构造。

## 明确不改项

- 不新增数据库模型或另造 Job 重试机制；复用已有失败镜头重试/跳过和成功节点复用。
- 不使用真实 API Key、不触发计费生成、不实现网页自动化或回调服务端点。
- 不把本地文件或 data URL 伪装为供应商可访问的参考 URL。

## 风险与兼容策略

- 新 Provider 只在用户明确选择为默认后生效，不改变现有视频 Provider。
- 以稳定 `external_task_id` 先查后发；不对网络未知提交自动重试。
- 外部 API 错误映射为鉴权、配额/模型、内容限制、参数或网络错误，且始终脱敏。

## FP-1 Provider 配置与诊断

### 服务：`/Users/a1/project/Trendlume/backend`

- [x] 先写失败用例：可灵配置能构造 Provider，连接诊断只做非计费任务查询。
- [x] 加入 `KlingVideoProvider`、ProviderManager 分支和首次预设。

### 服务：`/Users/a1/project/Trendlume/frontend`

- [x] 设置页增加可灵预设与模型、区域、分辨率、时长提示。

## FP-2 异步视频任务与幂等

### 服务：`/Users/a1/project/Trendlume/backend`

- [x] 先写失败用例：文生/图生路由、首尾帧约束、稳定 external task id、先查询复用和成功视频下载。
- [x] 实现提交、轮询、下载、状态/错误分类和本地素材前置拦截。

## FP-3 失败节点操作

### 服务：`/Users/a1/project/Trendlume/backend`

- [x] 回归既有单镜头失败重试/跳过用例，确认可灵复用现有流程，成功节点不重新提交。

## 验证

- `uv run pytest ../tests/test_kling_video.py ../tests/test_provider_manager.py ../tests/test_production_job_service.py -q`
- `uv run ruff check src/providers/video/kling_video.py src/services/provider_manager.py src/services/provider_bootstrap.py`
- 在 `frontend/` 执行 `npm run typecheck`。
