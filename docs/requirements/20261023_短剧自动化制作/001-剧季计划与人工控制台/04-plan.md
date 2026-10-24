# 开发计划 - 001 - 剧季计划与人工控制台

> 方案确认：2026-10-23
> 执行方式：直接在用户授权的 `main` 工作区开发；不提交、不推送。

## 修改范围

- 后端新增剧季计划领域模型、数据库迁移、API schema/route 和契约测试。
- 前端新增 API 类型、客户端请求与短剧项目的剧季自动化标签页。
- 更新初始迁移的表白名单，确保新库执行 `001 -> 002` 不会重复建表。

## 明确不改项

- 不改 LLM 调用、连续性资产自动提取、既有制作任务或媒体 Provider。
- 不改变非短剧项目的页面和 API 行为。
- 不提交、推送、合并或清理任何现有工作区改动。

## 风险与兼容策略

- 旧数据库执行 Alembic `upgrade head` 后才具备新表；启动校验给出明确升级错误。
- 新 API 只新增路径，不改变已有项目、任务或资料库接口。
- 使用 `expected_revision` 乐观锁；冲突返回既有 API 错误格式。

## 待办

- [x] 服务：`/Users/a1/project/Trendlume/backend` — 先新增失败的 API 契约测试，覆盖短剧校验、创建、集数、状态迁移和版本冲突。
- [x] 服务：`/Users/a1/project/Trendlume/backend` — 实现模型、schema、路由和注册，令契约测试通过。
- [x] 服务：`/Users/a1/project/Trendlume/backend` — 实现 `002` 数据库迁移及 schema 校验，并用临时数据库验证升级。
- [x] 服务：`/Users/a1/project/Trendlume/frontend` — 增加 API 类型/请求和剧季自动化标签页；读取 Next.js 16 本地指南后编写组件。
- [x] 服务：`/Users/a1/project/Trendlume/backend` — 执行相关 pytest、Ruff、迁移验证和运行中健康检查。
- [x] 服务：`/Users/a1/project/Trendlume/frontend` — 执行 TypeScript 检查并做本地页面/API 联调。
