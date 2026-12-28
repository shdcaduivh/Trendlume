"use client";

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Wand2 } from "lucide-react";
import { api, request } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

const groups = ["characters", "locations", "props"] as const;
type Group = (typeof groups)[number];
const labels = { characters: "人物", locations: "地点", props: "道具" };
const approve = {
  characters: api.approveDramaCharacter,
  locations: api.approveDramaLocation,
  props: api.approveDramaProp,
};
type Entry = { name: string; description: string };
type Saved = {
  name: string;
  id: string;
  description?: string;
  visual_description?: string;
  approval_status: string;
};
type Library = Record<Group, Entry[]>;
type Draft = Library & {
  title: string;
  synopsis: string;
  episode_number: number;
  core_conflict: string;
  ending_hook: string;
};
type Selection = Record<Group, string[]>;

export function EpisodeAssistant({
  projectId,
  content,
  number,
  resources,
  onDraft,
  onSelect,
  onBlock,
}: {
  projectId: string;
  content: string;
  number?: number;
  resources: Record<Group, Saved[]>;
  onDraft: (draft: Draft) => void;
  onSelect: (ids: Selection) => void;
  onBlock: (busy: boolean, preview: boolean) => void;
}) {
  const client = useQueryClient();
  const [draft, setDraft] = useState<Library>();
  const [original, setOriginal] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const url = "/projects/" + projectId + "/episode-drafts";
  const match = (group: Group, name: string) =>
    resources[group].find(
      (r) => r.name.trim().toLowerCase() === name.trim().toLowerCase(),
    );
  const pending = groups.flatMap((group) =>
    resources[group]
      .filter((r) => r.approval_status !== "approved")
      .map((row) => ({ group, row })),
  );
  const refresh = () =>
    Promise.all(
      groups.map((group) =>
        client.invalidateQueries({ queryKey: ["drama-" + group, projectId] }),
      ),
    );
  const run = async (label: string, action: () => Promise<boolean>) => {
    setBusy(label);
    setError("");
    onBlock(true, !!draft);
    let preview = !!draft;
    try {
      preview = await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : "请求失败，请重试");
    } finally {
      setBusy("");
      onBlock(false, preview);
    }
  };
  const generate = () =>
    run("正在整理剧情和连续性资料…", async () => {
      const result = await request<Draft>(url, {
        method: "POST",
        body: JSON.stringify({ content, episode_number: number }),
      });
      setOriginal(content);
      onDraft(result);
      const ids: Selection = { characters: [], locations: [], props: [] };
      let needsReview = false;
      for (const group of groups) {
        for (const item of result[group]) {
          const row = match(group, item.name);
          if (row?.approval_status === "approved") ids[group].push(row.id);
          else needsReview = true;
        }
      }
      onSelect(ids);
      setDraft(
        needsReview
          ? {
              characters: result.characters,
              locations: result.locations,
              props: result.props,
            }
          : undefined,
      );
      return needsReview;
    });
  const confirm = () =>
    run("正在保存资料…", async () => {
      const ids = await request<Selection>(url + "/confirm-resources", {
        method: "POST",
        body: JSON.stringify(draft),
      });
      await refresh();
      onSelect(ids);
      setDraft(undefined);
      return false;
    });
  const invalid =
    draft &&
    groups.some((group) => {
      const names = draft[group].map((item) => item.name.trim().toLowerCase());
      return (
        new Set(names).size !== names.length ||
        draft[group].some(
          (item) =>
            !item.name.trim() ||
            !item.description.trim() ||
            match(group, item.name)?.approval_status === "draft",
        )
      );
    });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={generate}
          disabled={!!busy || !content.trim()}
        >
          <Wand2 className="size-4" />
          {original ? "重新补齐本集" : "AI 一键补齐"}
        </Button>
        <span className="text-xs text-muted-foreground">
          {original
            ? "重新生成会替换本集标题、梗概、补充要求和未保存的资料。"
            : "输入剧情，自动整理标题、梗概、冲突、悬念和连续性资料。"}
        </span>
      </div>
      {original && (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer">查看生成前的输入</summary>
          <p className="whitespace-pre-wrap py-2">{original}</p>
        </details>
      )}
      {busy && (
        <p role="status" className="text-sm text-primary">
          {busy}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      {pending.map(({ group, row }) => (
        <div key={row.id} className="rounded-lg border p-3 text-sm">
          <p>
            已有待审{labels[group]} · {row.name}
          </p>
          <p className="my-2 text-xs">
            {row.description || row.visual_description}
          </p>
          <Button
            type="button"
            size="xs"
            variant="outline"
            disabled={!!busy}
            onClick={() =>
              run("审批中…", async () => {
                await approve[group](projectId, row.id);
                await refresh();
                return !!draft;
              })
            }
          >
            审批此项
          </Button>
        </div>
      ))}
      {draft && (
        <fieldset
          disabled={!!busy}
          className="space-y-3 rounded-xl border bg-secondary/10 p-3"
        >
          <p className="text-sm font-semibold">本集连续性资料</p>
          <p className="text-xs text-muted-foreground">
            同名资料直接复用。核对新增内容后，可一次保存、审批并选入本集。
          </p>
          {groups.map((group) => (
            <div key={group} className="space-y-2">
              <strong className="text-xs">{labels[group]}</strong>
              {draft[group].map((item, i) => {
                const saved = match(group, item.name);
                const update = (change: Partial<Entry>) =>
                  setDraft({
                    ...draft,
                    [group]: draft[group].map((v, j) =>
                      i === j ? { ...v, ...change } : v,
                    ),
                  });
                return (
                  <div
                    key={i}
                    className="grid gap-2 sm:grid-cols-[130px_1fr_auto]"
                  >
                    <Input
                      aria-label={labels[group] + "名称"}
                      value={item.name}
                      maxLength={120}
                      onChange={(e) => update({ name: e.target.value })}
                    />
                    {saved ? (
                      <p className="text-xs leading-5">
                        复用 ·{" "}
                        {saved.description ||
                          saved.visual_description ||
                          saved.name}
                      </p>
                    ) : (
                      <Textarea
                        rows={2}
                        aria-label={labels[group] + "描述"}
                        value={item.description}
                        maxLength={1500}
                        onChange={(e) =>
                          update({ description: e.target.value })
                        }
                      />
                    )}
                    {draft[group].length > 1 && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="xs"
                        onClick={() =>
                          setDraft({
                            ...draft,
                            [group]: draft[group].filter((_, j) => i !== j),
                          })
                        }
                      >
                        移除
                      </Button>
                    )}
                  </div>
                );
              })}
            </div>
          ))}
          {invalid && (
            <p className="text-xs text-destructive">
              请检查空白、重名或待审资料。
            </p>
          )}
          <Button type="button" size="sm" disabled={invalid} onClick={confirm}>
            确认并审批新增资料
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => {
              setDraft(undefined);
              onBlock(false, false);
            }}
          >
            放弃资料草稿
          </Button>
        </fieldset>
      )}
    </div>
  );
}
