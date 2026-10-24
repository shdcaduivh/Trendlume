# Trendlume

> A local-first AI workspace for short-form video and drama production. It keeps ideas, scripts, continuity assets, shots, voices and rendering in one reviewable, pausable and retryable workflow.

Trendlume follows a simple rule: AI prepares drafts; creators approve production. It is intended for a personal computer or a trusted private network. Availability of model providers, stock libraries and publishing accounts always depends on your credentials, permissions, quotas and platform policies.

[简体中文](README.md)

## What it does

| Mode | Starting point | Primary flow |
| --- | --- | --- |
| Knowledge video | Topic, trend or existing copy | Research and planning → script → storyboard → media generation and render |
| Commerce video | Product facts, product footage and creative brief | Product constraints → commercial storyboard → asset binding → render |
| Short drama | Premise or existing screenplay | Episodic scripts → continuity library → shots and character dialogue → per-episode production |

Shared capabilities include project and task management, shot editing, provider configuration and connectivity tests, local and stock assets, FFmpeg rendering, artifact download, WorkflowJob pause/resume/retry, model-call logs and step execution logs.

## Short-drama workflow

Short drama production is not a bulk "generate all videos" operation. The system can generate drafts and resource candidates, while the creator controls content approval and media generation for every episode.

```text
Premise / existing screenplay
        ↓
Generate or complete episode outlines, titles, conflicts, hooks and continuity
        ↓
Extract character, location and prop candidates as pending-approval resources
        ↓
Edit resources, attach reference images and voices, then approve continuity data
        ↓
Create or edit shots, character dialogue, voices and shot plans
        ↓
Creator starts one episode → freeze episode snapshot → run WorkflowJob
        ↓
Review logs and artifacts; make targeted edits or retries when needed
```

### Continuity and character voices

- Screenplay analysis produces editable character, location and prop candidates; approved resources are not overwritten.
- Character records can hold appearance, age stage, wardrobe rules, continuity notes, reference images and an individual voice. Reusing those constraints within the same age stage reduces visual drift between shots.
- Dialogue is split by character into separate audio tracks. Production checks the character–dialogue–resource–voice mapping, rather than silently falling back to one narrator when character data is missing.
- The continuity library supports single-item approval and bulk approval of pending resources. Changes create a new pending version.

### Production gates

Before an episode can start, Trendlume checks content approval, production template, approved continuity resources, at least one approved Shot, character dialogue and voices, and usable generation providers. The **WorkflowJob** is the source of truth for execution; the Task stores content approval and production lifecycle state.

> Each episode is started explicitly by the user. Creating a season plan, completing scripts or extracting resources never starts bulk media generation or cloud-model spending.

## Run from source

### Requirements

| Tool | Requirement | Purpose |
| --- | --- | --- |
| Python | 3.11+ | Backend runtime |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | Current stable release | Python dependency and environment manager |
| Node.js | Node 20+ LTS recommended | Frontend runtime |
| npm | Included with Node.js | Frontend dependencies |
| FFmpeg / ffprobe | Available on `PATH` | Media rendering and inspection |

On macOS, install the base tools with:

```bash
brew install uv node ffmpeg
```

### Start the backend

From the repository root:

```bash
cp backend/.env.example backend/.env
uv sync --directory backend --extra dev
uv run --directory backend playwright install chromium
uv run --directory backend alembic upgrade head
uv run --directory backend uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --reload
```

- Health check: <http://127.0.0.1:8000/api/v1/health>
- Development API docs: <http://127.0.0.1:8000/docs>

### Start the frontend

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://127.0.0.1:3000>.

### Initial setup

Open **System Settings** and configure only the providers you intend to use:

1. Set up an LLM for scripts, premises and continuity candidates.
2. Set up image/video generation providers or local ComfyUI.
3. Set up TTS and select or edit individual voices for drama characters.
4. Add Pexels or Pixabay credentials if you need stock video.
5. Publishing accounts are optional; rely on actual authorization, account permissions and publishing receipts.

A successful provider test confirms a connectivity or test request only. It does not guarantee model access, quota, content-policy approval or the availability of required workflow nodes.

## Docker Compose

For containerized local or private-network operation:

```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
```

- Frontend: <http://127.0.0.1:8080> (override with `FRONTEND_PORT`)
- Backend health: <http://127.0.0.1:8000/api/v1/health>
- Logs: `docker compose logs -f backend` and `docker compose logs -f frontend`

Runtime data lives in `./data/`, including the SQLite database, credential key material and generated artifacts. Back it up before an upgrade or rebuild.

## Provider scope

The following describes adapter scope, not a promise that every account or model is available by default.

| Category | Current adapter scope | Notes |
| --- | --- | --- |
| LLM | OpenAI-compatible APIs, DeepSeek, Claude, Cloudflare and Ollama configuration | Used for scripts, extraction and planning; settings determine actual availability |
| Image/video | ComfyUI, Volcengine Ark, Alibaba Bailian, Google and RunningHub configuration | Model ID, region, access and content policy are provider-controlled |
| TTS | Edge-TTS, Volcengine Doubao and configuration | Network and provider restrictions may fail; drama audio is character-specific |
| Stock video | Pexels and Pixabay | Follow each service's API and licensing rules |
| Publishing | Publishing-account and scheduling capabilities | Requires real authorization, account permission and platform flow; Hongguo or unintegrated official APIs are not promised as automated publishing |

## Artifacts, logs and recovery

Each WorkflowJob records its step state and errors. A completed task can expose artifacts such as:

- `final_video`: rendered MP4;
- `scene_clip`: shot-level clips;
- `render_manifest`: rendering manifest;
- SRT/ASS subtitles and timeline support files.

System Settings contains model-call logs with provider, duration, state and redacted error summaries. Task and Job pages contain step execution logs. Investigate the failed step, provider response and frozen Job snapshot before a targeted retry to avoid regenerating successful shots.

### FFmpeg subtitles

SRT/ASS files are retained as standalone artifacts. If the local FFmpeg build has no `ass` filter (check with `ffmpeg -hide_banner -filters | rg ' ass '`), video can still render without burned-in subtitles. Install an FFmpeg build with `libass` for hard subtitles.

## Troubleshooting

| Symptom | Check first |
| --- | --- |
| Cannot connect to `http://127.0.0.1:8188` | Confirm ComfyUI is running, the port matches, and required workflow nodes/models are installed. If 8188 is occupied, reuse that process or choose another port for a new instance. |
| Cloud image/video provider returns 400/404 | Verify model ID, region, account allowlist/permission, request capability and provider content-policy response. |
| Start-production button is disabled | Read the preparation gate: common causes are unapproved Shots/resources, missing dialogue or voices, or an unavailable provider. |
| The result has only narration or missing characters | Add character dialogue, bind characters and voices, approve and attach reference images for characters/locations/props, then create a new Job. |
| `FFmpeg ... No such filter: 'ass'` | Install an FFmpeg build with `libass`, or use the retained external subtitle artifact. |
| QR scan does not bind a publishing account | A scan alone is insufficient. Complete platform authorization and session/callback handling, then verify the binding result and publishing receipt. |

## Security and data

Trendlume is for single-creator use on a local or trusted private network. It does **not** provide multi-tenant isolation or a complete public-internet authentication boundary. Do not expose ports 3000 or 8000 directly to the internet.

- Provider credentials use `ENCRYPTION_KEY` / `CREDENTIAL_ENCRYPTION_KEY`; replace the example values in `.env` for production use.
- `data/` contains projects, SQLite data, assets, media and key material. Back it up, and do not commit or publicly share it.
- You are responsible for permissions covering external assets, likenesses, voices and published content.

## Development checks

```bash
uv run --directory backend ruff check src tests
uv run --directory backend pytest

cd frontend
npm run typecheck
npm run build
```

## License

Licensed under [Apache License 2.0](LICENSE).
