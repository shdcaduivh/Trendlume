# 实施计划 - 007 - 情感语音合成能力

## 修改范围

- `backend/src/providers/tts/volcengine_tts.py`
- `backend/src/services/generation_service.py`
- `frontend/src/components/projects/drama-resource-workspace.tsx`
- `tests/test_volcengine_providers.py`

不改审批状态机、剧本对白提取与非豆包 Provider 请求格式。

## 待办

- [x] 服务：`/Users/a1/project/Trendlume/backend` — 先写豆包情感请求体失败用例，再实现可选参数和 1–5 强度归一化。
- [x] 服务：`/Users/a1/project/Trendlume/backend` — 将角色配音 profile 写入逐句音轨和时间线；非豆包写兼容性提示但不中断合成。
- [x] 服务：`/Users/a1/project/Trendlume/frontend` — 人物资料库增加情感偏好和强度编辑字段，沿用待审批保存。
- [x] 服务：`/Users/a1/project/Trendlume/backend` — 跑豆包 Provider 定向回归与 Ruff。
- [x] 服务：`/Users/a1/project/Trendlume/frontend` — 跑 TypeScript 检查。
- [ ] 待人工：配置已授权的豆包 `X-Api-Key` 和支持情感的音色，执行真实逐句合成验证。
