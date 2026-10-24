# Trendlume

> 面向本地创作者的 AI 短视频与短剧生产工作台：把灵感、脚本、连续性资源、分镜、配音和渲染放进一条可审核、可暂停、可重试的工作流。

Trendlume 以“AI 生成草稿，创作者确认后再生产”为原则。它适合在个人电脑或受信任的私有网络中使用；外部模型、素材库和发布平台是否可用，始终取决于你的账号、密钥、模型权限及平台规则。

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg?style=flat-square)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16-black?style=flat-square&logo=next.js&logoColor=white)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev/)

[English](README_EN.md)

## 能做什么

| 模式 | 起点 | 主要流程 |
| --- | --- | --- |
| 知识科普 | 主题、热点或已有文案 | 调研与策划 → 脚本 → 分镜 → 媒体生成与渲染 |
| 电商带货 | 商品事实、实拍素材和创意方案 | 商品约束校验 → 商业分镜 → 素材绑定 → 合成 |
| 故事短剧 | 剧情设想或已有剧本 | 分集剧本 → 连续性资料库 → 分镜与角色对白 → 逐集生产 |

通用能力包括：项目和任务管理、分镜编辑、图片/视频/配音 Provider 配置与连通性测试、本地素材与在线素材检索、FFmpeg 合成、产物下载、WorkflowJob 暂停/继续/重试，以及模型调用和各步骤执行日志。

## 短剧工作流

短剧不是一次性批量出片。系统可以协助生成草稿和候选资源，但关键内容与每一集的媒体生产都由用户确认。

```text
剧情设想 / 已有剧本
        ↓
AI 生成或补全分集大纲、标题、冲突、结尾钩子与承接
        ↓
从剧本提取人物、地点、道具候选（保存为待审批资源）
        ↓
人工编辑、补充参考图/音色并审批连续性资料
        ↓
生成或编辑镜头、角色对白、角色音色和分镜计划
        ↓
用户逐集点击“开始生产” → 冻结本集快照 → WorkflowJob 执行
        ↓
查看步骤日志、预览/下载产物，按需局部修改和重试
```

### 连续性与角色配音

- 剧本分析会生成可编辑的人物、地点和道具候选，不会直接覆盖已审批资源。
- 人物资料可保存外观、年龄阶段、服装规则、连续性备注、参考图和独立音色；同一年龄阶段会复用同一人物设定与参考图约束，以降低跨镜头外貌漂移。
- 对白按角色拆分并生成独立声轨。生产前会检查“角色—对白—人物资源—音色”的映射；缺少角色对白或音色时，任务会停在准备检查而不会悄悄退化成单一旁白。
- 资料库支持逐项审批与一键审批待审批资源。审批后的资源受保护；需要变更时创建新的待审批版本。

### 生产前检查

开始某一集生产前，系统会检查该集的内容审核、项目模板/生产方案、已审批的人物/地点/道具、至少一个已审批 Shot、角色对白及音色、可用的生成 Provider 等条件。实际执行状态以该集的 **WorkflowJob** 为准；Task 仅保存内容审核和生产生命周期。

> 每一集必须由用户单独点击生产。创建剧季计划、补剧本或提取资源不会自动批量生成视频，也不会自动产生云端模型费用。

## 快速开始（源码开发）

### 前置条件

| 工具 | 要求 | 用途 |
| --- | --- | --- |
| Python | 3.11+ | 后端运行环境 |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | 最新稳定版 | Python 依赖与虚拟环境管理 |
| Node.js | 20+ LTS 建议 | 前端运行环境 |
| npm | 随 Node.js 提供 | 前端依赖管理 |
| FFmpeg / ffprobe | 已加入 `PATH` | 音视频合成和探测 |

在 macOS 上可用 Homebrew 安装基础依赖：

```bash
brew install uv node ffmpeg
```

### 1. 启动后端

在仓库根目录打开终端：

```bash
cp backend/.env.example backend/.env
uv sync --directory backend --extra dev
uv run --directory backend playwright install chromium
uv run --directory backend alembic upgrade head
uv run --directory backend uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --reload
```

健康检查：<http://127.0.0.1:8000/api/v1/health>。开发模式下的接口文档：<http://127.0.0.1:8000/docs>。

### 2. 启动前端

另开一个终端：

```bash
cd frontend
npm ci
npm run dev
```

打开 <http://127.0.0.1:3000>。

### 3. 第一次配置

进入「系统设置」，按实际要使用的能力配置并测试 Provider：

1. 配置一个语言模型，用于脚本、剧情设想和连续性资源候选。
2. 按需配置图像和视频生成服务，或接入本地 ComfyUI。
3. 配置语音合成服务，并为短剧人物选择或编辑独立音色。
4. 如需在线素材，配置 Pexels 或 Pixabay 的访问凭据。
5. 发布账号属于可选配置；先以平台授权页面、可用凭据和实际发布回执为准。

Provider 的“测试成功”只表示当前连通性或一次测试请求成功，不替代实际模型权限、额度、内容安全策略和工作流节点检查。

## Docker Compose

需要容器化运行时，可以在仓库根目录执行：

```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
```

- 前端：<http://127.0.0.1:8080>（可用 `FRONTEND_PORT` 覆盖）
- 后端健康检查：<http://127.0.0.1:8000/api/v1/health>
- 查看日志：`docker compose logs -f backend`、`docker compose logs -f frontend`

容器运行数据保存在本地 `./data/`，包括 SQLite 数据库、加密凭据密钥和生成产物。升级或重建前请备份该目录。

## Provider 与外部服务

下表描述的是适配层范围，不表示默认拥有所有服务的账号或模型权限。

| 类别 | 当前适配范围 | 说明 |
| --- | --- | --- |
| 语言模型 | OpenAI 兼容接口、DeepSeek、Claude、Cloudflare、Ollama 等配置项 | 用于脚本、提取与策划；以系统设置中保存的 Provider 为准 |
| 图像/视频生成 | ComfyUI、火山方舟、阿里云百炼、Google、RunningHub 等配置项 | 云端模型名称、区域、账户权限和内容策略由服务商决定 |
| 语音合成 | Edge-TTS、火山引擎豆包语音等配置项 | 网络、账号策略或服务商限制可能导致失败；短剧按角色分别生成 |
| 素材库视频 | Pexels、Pixabay | 搜索和下载需遵守各服务的许可和 API 规则 |
| 发布渠道 | 发布账号/排期能力 | 仅在授权、账号权限和平台页面流程都满足时可用；不承诺红果或其他未接入官方 API 的平台自动发布 |

## 产物、日志与可恢复性

每个 WorkflowJob 记录步骤状态与错误信息。完成后通常可在任务中下载：

- `final_video`：最终 MP4；
- `scene_clip`：分镜片段；
- `render_manifest`：渲染清单；
- 字幕文件（SRT/ASS）和时间轴等辅助产物。

系统设置中的调用日志用于查看模型请求、Provider、耗时、状态和脱敏后的错误摘要；任务/Job 页面用于查看每一步执行日志。遇到失败时，优先从失败步骤、Provider 响应和 Job 快照定位，再做局部重试，避免重复生成已成功的镜头。

### FFmpeg 字幕提示

系统可以保留 SRT/ASS 字幕作为独立产物。若本机 FFmpeg 缺少 `ass` 滤镜（运行 `ffmpeg -hide_banner -filters | rg ' ass '` 可检查），视频仍可在不烧录字幕的模式下渲染；安装带 `libass` 的 FFmpeg 后即可启用硬字幕效果。

## 常见问题

| 现象 | 优先检查 |
| --- | --- |
| 无法连接 `http://127.0.0.1:8188` | ComfyUI 是否已启动、端口是否一致、工作流节点和模型是否已安装。8188 被占用时应复用现有进程或为新实例指定其他端口。 |
| 云端图像/视频模型返回 400/404 | 模型 ID、区域、账号白名单/权限、请求能力（图生视频或文生视频）和服务商内容审核结果。 |
| 生产按钮不可点击 | 查看生产准备提示；常见原因是未审批 Shot、未审批连续性资源、角色没有对白或音色、Provider 不可用。 |
| 成片只有旁白或人物缺失 | 补全角色对白、绑定人物与音色、审批并为人物/场景/道具绑定参考图，然后重新创建该集 Job。 |
| `FFmpeg ... No such filter: 'ass'` | 使用带 `libass` 的 FFmpeg，或使用系统保留的外挂字幕产物。 |
| 扫码后发布账号没有绑定 | 扫码不是充分条件；还需完成平台侧授权、回调/会话保存和账号权限校验。请以绑定结果与发布回执为准。 |

## 安全与数据

Trendlume 当前面向本地或私有可信网络下的单人创作，**没有多租户隔离或完整的公网鉴权安全边界**。不要把 3000/8000 端口直接暴露到公网。

- Provider 凭据通过系统设置保存，并使用 `ENCRYPTION_KEY` / `CREDENTIAL_ENCRYPTION_KEY` 加密；生产环境必须替换 `.env` 中的示例值。
- `data/` 包含项目、SQLite 数据库、资源、音视频和密钥材料。请定期备份，且不要提交到版本库或公开网盘。
- 外部素材、人物肖像、配音和发布内容由使用者负责取得合法授权并遵守目标平台规则。

## 项目结构

```text
Trendlume/
├── backend/                 # FastAPI、数据库迁移、Provider、工作流与渲染服务
│   ├── src/api/             # 项目、任务、分镜、Job、Provider、日志和发布接口
│   ├── src/providers/       # LLM、图像、视频、TTS、素材与发布适配器
│   └── src/services/        # 剧本、连续性、生产、渲染、日志等业务服务
├── frontend/                # Next.js 工作台
│   └── src/components/      # 项目、短剧、分镜、设置和日志页面组件
├── data/                    # 本地运行时数据（自动生成，勿提交）
├── tests/                   # 后端自动化测试
├── docker-compose.yml       # 容器编排
└── docs/                    # 需求、设计和辅助文档
```

## 开发验证

```bash
uv run --directory backend ruff check src tests
uv run --directory backend pytest

cd frontend
npm run typecheck
npm run build
```

## 许可证

本项目采用 [Apache License 2.0](LICENSE)。
