# 实施计划 - 012 - TikTok 发布

- [x] 服务：扩展平台与凭据枚举，允许以 `tiktok` 平台和 `oauth` 凭据类型保存官方授权结果。
- [x] 前端：在“系统设置 → 平台分发”提供 Client Key、Client Secret 与可配置 OAuth 回调地址的加密配置入口。
- [x] 回归：Schema 定向测试、Ruff 与前端 TypeScript 检查通过。
- [ ] 待官方前置：注册 TikTok 应用，获得 `video.publish` 审核、Client Key/Secret 与允许的回调地址。
- [ ] 待凭据到位：实现并验收官方 OAuth 回调、Creator Info、Direct Post 初始化、上传与状态查询；不得使用 Cookie 或浏览器自动化替代。
