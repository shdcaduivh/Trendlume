"use client";

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type Item = { id: string; name: string; kind: string };
type Config = {
  mode: string;
  effort: string;
  categories: string[];
  default_voice: string;
  style: string;
  has_key: boolean;
  voices: string[];
  engines: Item[];
};
type Shot = { title: string; line: string; visual: string; color: string };
type Board = { shots: Shot[] };
type Film = { id: string; url: string };
type Audit = {
  checks: string[];
  track_warning: boolean;
  passed: boolean;
  feedback: string;
  revised?: Board;
};
const capabilities = [
  ["llm", "语言模型", "剧本、分镜与成片审查"],
  ["search", "事实检索", "Web Search · 需 API Key"],
  ["image", "图像生成", "参考图与生图 · 需 API Key"],
  ["video", "视频生成", "Canvas 动画与 FFmpeg"],
  ["material", "素材库视频", "对原素材商的候选结果排序"],
  ["tts", "语音合成", "Realtime 配音 · 需 API Key"],
];
const blank = (): Shot => ({
  title: "",
  line: "",
  visual: "orbit",
  color: "#73e3d0",
});
const field =
  "min-w-0 w-full rounded-lg border bg-background px-3 py-2 text-sm";
const panel = "space-y-4 rounded-xl border bg-card p-4 lg:p-5";
const note = "text-xs leading-5 text-muted-foreground";
const grid = "grid gap-3 sm:grid-cols-2";
const post = <T,>(route: string, data: unknown, method = "POST") =>
  request<T>("/astra" + route, { method, body: JSON.stringify(data) });

export function AstraStudio() {
  const query = useQueryClient();
  const settings = useQuery({
    queryKey: ["astra"],
    queryFn: () => request<Config>("/astra"),
    staleTime: 0,
  });
  const assets = useQuery({
    queryKey: ["astra-assets"],
    queryFn: () => request<Item[]>("/astra/assets"),
  });
  const [cfg, setCfg] = useState<Config>();
  const [key, setKey] = useState("");
  const [clear, setClear] = useState(false);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [prompt, setPrompt] = useState("");
  const [count, setCount] = useState(3);
  const [seconds, setSeconds] = useState(12);
  const [ratio, setRatio] = useState("9:16");
  const [board, setBoard] = useState<Board>({ shots: [blank()] });
  const [voice, setVoice] = useState(false);
  const [music, setMusic] = useState("");
  const [image, setImage] = useState("");
  const [engine, setEngine] = useState("");
  const [consent, setConsent] = useState(false);
  const [film, setFilm] = useState<Film>();
  const [video, setVideo] = useState("");
  const [audit, setAudit] = useState<Audit>();
  const [share, setShare] = useState(false);
  const [revise, setRevise] = useState(false);
  useEffect(() => {
    if (settings.data && !cfg) setCfg(settings.data);
  }, [settings.data, cfg]);
  if (settings.error || assets.error)
    return <p role="alert">{(settings.error || assets.error)?.message}</p>;
  if (!cfg) return <p>读取 Astra 配置…</p>;
  const items = assets.data || [];
  const options = (kinds: string[]) =>
    items
      .filter((x) => kinds.includes(x.kind))
      .map((x) => (
        <option value={x.id} key={x.id}>
          {x.name}
        </option>
      ));
  const patch = (v: Partial<Config>) => {
    setCfg({ ...cfg, ...v });
    setMessage("");
  };
  const change = (i: number, v: Partial<Shot>) =>
    setBoard({
      shots: board.shots.map((s, j) => (j === i ? { ...s, ...v } : s)),
    });
  const body = { ...cfg, api_key: key || undefined, clear_key: clear };
  const use_codex_once = !settings.data?.categories.includes("llm");
  const brief = { prompt, count, seconds, use_codex_once };
  const execute = async (label: string, work: () => Promise<void>) => {
    if (busy) return;
    setBusy(label);
    setMessage("");
    setError("");
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : "请求失败");
    } finally {
      setBusy("");
    }
  };
  const save = () =>
    execute("保存", async () => {
      const saved = await post<Config>("", body, "PUT");
      setCfg(saved);
      setKey("");
      setClear(false);
      query.setQueryData(["astra"], saved);
      for (const q of ["providers", "system-config-summary", "voices"])
        void query.invalidateQueries({ queryKey: [q] });
      setMessage("已保存。新的任务将使用选中的能力。");
    });
  const produce = () =>
    execute("制作", async () => {
      const result = await post<Film>("/produce", {
        board,
        seconds,
        ratio,
        narration: voice,
        music_id: music || null,
        image_id: image || null,
        engine_id: engine || null,
        consent,
        direction: prompt.slice(0, 1000),
      });
      setFilm(result);
      setVideo(result.id);
      setAudit(undefined);
      setShare(false);
      setConsent(false);
      await assets.refetch();
      setMessage("已写入素材库");
    });
  return (
    <div className="space-y-4">
      {(busy || message || error) && (
        <div
          role="status"
          className={
            "sticky top-2 z-10 rounded-lg border bg-background p-3 text-sm shadow-sm " +
            (error ? "text-destructive" : "text-primary")
          }
        >
          {busy ? busy + "中…" : error || message}
        </div>
      )}
      <fieldset disabled={!!busy} className="min-w-0 space-y-4">
        <section className={panel}>
          <div>
            <h2 className="text-lg font-semibold">Astra 创作中心</h2>
            <p className={note}>
              GPT-6.3 Astra ·
              选中的服务将成为默认项。取消选择后恢复原服务，素材库仅调整排序。
            </p>
          </div>
          <div className={grid}>
            <label>
              接入方式
              <select
                className={field}
                value={cfg.mode}
                onChange={(e) => patch({ mode: e.target.value })}
              >
                <option value="codex">本机 Codex CLI</option>
                <option value="api">OpenAI Responses API</option>
              </select>
            </label>
            <label>
              推理强度
              <select
                className={field}
                value={cfg.effort}
                onChange={(e) => patch({ effort: e.target.value })}
              >
                {["low", "medium", "high", "xhigh", "max"].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
          </div>
          <label className="block text-sm">
            OpenAI API Key
            <Input
              type="password"
              autoComplete="off"
              disabled={clear}
              value={key}
              placeholder={
                cfg.has_key ? "已加密保存，留空沿用" : "仅调用 API 时需要"
              }
              onChange={(e) => setKey(e.target.value)}
            />
          </label>
          {cfg.has_key && (
            <label className={note}>
              <input
                type="checkbox"
                checked={clear}
                onChange={(e) => {
                  setClear(e.target.checked);
                  setKey("");
                }}
              />{" "}
              清除已保存的 API Key
            </label>
          )}
          <div className={grid}>
            {capabilities.map(([id, name, hint]) => {
              const on = cfg.categories.includes(id);
              return (
                <label
                  key={id}
                  className={
                    "flex cursor-pointer items-center gap-3 rounded-lg border p-3 " +
                    (on ? "border-primary/50 bg-primary/5" : "")
                  }
                >
                  <input
                    type="checkbox"
                    checked={on}
                    onChange={() =>
                      patch({
                        categories: on
                          ? cfg.categories.filter((x) => x !== id)
                          : [...cfg.categories, id],
                      })
                    }
                  />
                  <span>
                    <strong className="block text-sm">{name}</strong>
                    <span className={note}>{hint}</span>
                  </span>
                </label>
              );
            })}
          </div>
          {cfg.categories.includes("tts") && (
            <div className={grid}>
              <label>
                音色
                <select
                  className={field}
                  value={cfg.default_voice}
                  onChange={(e) => patch({ default_voice: e.target.value })}
                >
                  {cfg.voices.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              <label>
                配音风格
                <Input
                  value={cfg.style}
                  maxLength={120}
                  onChange={(e) => patch({ style: e.target.value })}
                />
              </label>
            </div>
          )}
          <p className={note}>
            本机模式通过 Codex 账户请求模型，内容会发送给模型服务。API
            另行计费。检测只检查登录或模型可见性。
          </p>
          <div className="flex flex-wrap gap-2">
            <Button onClick={save}>保存配置</Button>
            <Button
              variant="outline"
              onClick={() =>
                execute("检测", async () =>
                  setMessage(
                    (await post<string[]>("/probe", body)).join(" · "),
                  ),
                )
              }
            >
              检测连接
            </Button>
          </div>
        </section>
        <section className={panel}>
          <h3 className="font-semibold">分镜与制作</h3>
          <textarea
            className={field}
            rows={3}
            maxLength={3000}
            placeholder="输入主题、受众和镜头要求。也可直接手填分镜。"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />
          <div className="flex flex-wrap items-end gap-3">
            <label>
              计划镜数
              <select
                className={field}
                value={count}
                onChange={(e) => setCount(+e.target.value)}
              >
                {[1, 2, 3, 4, 5, 6].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <label>
              总时长（秒）
              <Input
                type="number"
                min={2}
                max={60}
                value={seconds}
                onChange={(e) => setSeconds(+e.target.value)}
              />
            </label>
            <label>
              画幅
              <select
                className={field}
                value={ratio}
                onChange={(e) => setRatio(e.target.value)}
              >
                {["9:16", "16:9", "1:1"].map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            </label>
            <Button
              disabled={!prompt.trim()}
              onClick={() =>
                execute("分镜生成", async () => {
                  setBoard(await post<Board>("/plan", brief));
                  setConsent(false);
                })
              }
            >
              {use_codex_once ? "用本机 Codex 生成分镜草稿" : "生成分镜草稿"}
            </Button>
          </div>
          <p className={note}>
            生成草稿会替换下方分镜。
            {use_codex_once
              ? "未设为默认时，生成草稿和抽检将单次调用本机 Codex（低推理强度），消耗账户额度。"
              : "生成草稿和抽检使用已保存的 Astra 语言模型。"}
            手填分镜、无配音的本地动画不调用模型。
          </p>
          {board.shots.map((s, i) => (
            <div key={i} className="space-y-2 rounded-lg border p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className={note}>镜头 {i + 1}</span>
                <Input
                  className="min-w-28 flex-1"
                  placeholder="标题"
                  maxLength={24}
                  value={s.title}
                  onChange={(e) => change(i, { title: e.target.value })}
                />
                <select
                  aria-label="动画类型"
                  className="rounded border bg-background p-2"
                  value={s.visual}
                  onChange={(e) => change(i, { visual: e.target.value })}
                >
                  <option value="orbit">轨道动画</option>
                  <option value="chart">柱状动画</option>
                  <option value="presenter">虚拟主持人</option>
                </select>
                <input
                  aria-label="强调色"
                  type="color"
                  value={s.color}
                  onChange={(e) => change(i, { color: e.target.value })}
                />
                {board.shots.length > 1 && (
                  <Button
                    variant="ghost"
                    onClick={() =>
                      setBoard({ shots: board.shots.filter((_, j) => j !== i) })
                    }
                  >
                    删除
                  </Button>
                )}
              </div>
              <Input
                placeholder="字幕与台词"
                value={s.line}
                maxLength={80}
                onChange={(e) => change(i, { line: e.target.value })}
              />
            </div>
          ))}
          <Button
            variant="outline"
            disabled={board.shots.length >= 6}
            onClick={() => setBoard({ shots: [...board.shots, blank()] })}
          >
            添加镜头
          </Button>
          <div className={grid}>
            <label>
              制作方式
              <select
                className={field}
                value={engine}
                onChange={(e) => {
                  setEngine(e.target.value);
                  setConsent(false);
                }}
              >
                <option value="">本地编程动画</option>
                {cfg.engines.map((x) => (
                  <option key={x.id} value={x.id}>
                    真人 / 数字人 · {x.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              背景 / 人物参考图
              <select
                className={field}
                value={image}
                onChange={(e) => {
                  setImage(e.target.value);
                  setConsent(false);
                }}
              >
                <option value="">不使用</option>
                {options(["image"])}
              </select>
            </label>
            <label>
              配乐或音效
              <select
                className={field}
                value={music}
                onChange={(e) => setMusic(e.target.value)}
              >
                <option value="">不混音</option>
                {options(["bgm", "audio"])}
              </select>
            </label>
            <label className="self-center">
              <input
                type="checkbox"
                checked={voice}
                onChange={(e) => {
                  setVoice(e.target.checked);
                  setConsent(false);
                }}
              />{" "}
              使用当前默认语音服务配音
            </label>
          </div>
          <p className={note}>
            {engine
              ? "外部制作使用需求前 1000 字、标题和台词，限单镜头 2–15 秒。配音需供应商支持音频驱动。"
              : "本地动画支持 2–60 秒，虚拟主持人按音量开合嘴部。写实人物需先在视频生成页配置外部引擎。"}{" "}
            每镜最多调用一次配音，外部视频生成可能另行计费。请标明 AI 合成声音。
          </p>
          {engine && (
            <label className="block">
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
              />{" "}
              我拥有素材使用授权，同意发送所选图片、台词及配音到该视频服务
            </label>
          )}
          <Button
            disabled={
              board.shots.some((s) => !s.title.trim() || !s.line.trim()) ||
              (!!engine &&
                (!consent || seconds > 15 || board.shots.length !== 1))
            }
            onClick={produce}
          >
            {engine ? "提交外部生成" : "渲染本地 MP4"}
          </Button>
          {film && (
            <div className="space-y-2">
              <video
                className="max-h-96 w-full rounded-lg bg-black"
                controls
                src={film.url}
              />
              <a className="text-primary" download="Astra.mp4" href={film.url}>
                下载 MP4
              </a>
            </div>
          )}
        </section>
        <section className={panel}>
          <h3 className="font-semibold">成片抽检</h3>
          <select
            aria-label="待审视频"
            className={field}
            value={video}
            onChange={(e) => {
              setVideo(e.target.value);
              setAudit(undefined);
              setShare(false);
            }}
          >
            <option value="">选择素材库中的 MP4</option>
            {options(["video"])}
          </select>
          <p className={note}>
            参照上方创作需求抽取最多 6 帧，检查字幕、构图和人物一致性。限 100
            MB、5 分钟内。本地比较音画起点和时长，不判断口型同步。
          </p>
          <label className="block">
            <input
              type="checkbox"
              checked={share}
              onChange={(e) => setShare(e.target.checked)}
            />{" "}
            同意将抽帧和创作需求发送给 Astra
          </label>
          <label className="block">
            <input
              type="checkbox"
              checked={revise}
              onChange={(e) => setRevise(e.target.checked)}
            />{" "}
            未通过时再生成一版分镜供确认，不自动制作
          </label>
          <Button
            disabled={!share || !video || !prompt.trim()}
            onClick={() =>
              execute("抽检", async () => {
                setAudit(
                  await post<Audit>("/review", {
                    video_id: video,
                    brief: prompt,
                    use_codex_once,
                    consent: share,
                    revise,
                    count,
                    seconds,
                  }),
                );
                setShare(false);
              })
            }
          >
            {use_codex_once ? "用本机 Codex 抽检" : "开始抽检"}
          </Button>
          {audit && (
            <div>
              <strong>{audit.passed ? "画面抽检通过" : "建议修改"}</strong>
              <p>{audit.feedback}</p>
              <div className={note}>本地核对（字符数含标点）</div>
              {audit.checks.map((item) => (
                <p key={item} className={note}>
                  {item}
                </p>
              ))}
              {audit.track_warning && (
                <p className="text-amber-600">
                  音画轨道差异超过 250 毫秒，建议复核。
                </p>
              )}
              {audit.revised && (
                <Button
                  variant="outline"
                  onClick={() => setBoard(audit.revised!)}
                >
                  用修订稿替换分镜
                </Button>
              )}
            </div>
          )}
        </section>
      </fieldset>
    </div>
  );
}
