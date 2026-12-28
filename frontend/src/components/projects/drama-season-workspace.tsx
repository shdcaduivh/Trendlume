"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, Sparkles, Square } from "lucide-react";

import { api } from "@/lib/api-client";
import type { DramaSeasonPlanAction } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";

const statusLabels = {
  draft: "草稿待确认",
  ready_for_script: "已确认，等待剧本生成",
  paused: "已暂停",
  terminated: "已终止",
} as const;

export function DramaSeasonWorkspace({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [premise, setPremise] = React.useState("");
  const [topic, setTopic] = React.useState("");
  const [genre, setGenre] = React.useState("");
  const [episodeCount, setEpisodeCount] = React.useState(8);
  const [episodeDuration, setEpisodeDuration] = React.useState(90);
  const [editingEpisodeId, setEditingEpisodeId] = React.useState<string | null>(null);
  const [draftTitle, setDraftTitle] = React.useState("");
  const [draftScript, setDraftScript] = React.useState("");
  const [draftOpeningContinuity, setDraftOpeningContinuity] = React.useState("");
  const [impactMessage, setImpactMessage] = React.useState("");
  const [exceptionReason, setExceptionReason] = React.useState("");
  const [selectedCandidateIds, setSelectedCandidateIds] = React.useState<Set<string>>(new Set());
  const safeEpisodeDuration = Number.isFinite(episodeDuration) && episodeDuration >= 15
    ? episodeDuration
    : 90;
  const planQuery = useQuery({
    queryKey: ["drama-season-plan", projectId],
    queryFn: () => api.getDramaSeasonPlan(projectId),
  });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["drama-season-plan", projectId] });
  const createMutation = useMutation({
    mutationFn: async () => {
      const plan = await api.createDramaSeasonPlan(projectId, {
        premise: premise.trim(),
        genre: genre.trim(),
        episode_count: episodeCount,
        episode_duration_seconds: safeEpisodeDuration,
      });
      return api.runDramaSeasonAutomation(projectId, plan.id);
    },
    onSuccess: () => {
      toast("自动化工作流已完成：剧本、任务与连续性资产候选已准备；请逐集点击生成本集。", "success");
      invalidate();
    },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const premiseDraftMutation = useMutation({
    mutationFn: () => api.generateDramaPremiseDraft(projectId, {
      topic: topic.trim(),
      genre: genre.trim(),
      episode_count: episodeCount,
      episode_duration_seconds: safeEpisodeDuration,
    }),
    onSuccess: (draft) => {
      setPremise(draft.premise);
      toast("AI 剧情设想已填入，可继续人工修改后生成剧季。", "success");
    },
    onError: (error: Error) => toast(`生成剧情设想失败：${error.message}`, "error"),
  });
  const controlMutation = useMutation({
    mutationFn: (action: DramaSeasonPlanAction) => {
      const plan = planQuery.data;
      if (!plan) throw new Error("剧季计划不存在");
      return api.controlDramaSeasonPlan(projectId, plan.id, {
        action,
        expected_revision: plan.revision,
      });
    },
    onSuccess: (_, action) => {
      toast(`剧季计划已${action === "pause" ? "暂停" : action === "resume" ? "继续" : action === "terminate" ? "终止" : "确认"}。`, "success");
      invalidate();
    },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const generateMutation = useMutation({
    mutationFn: async () => {
      const plan = planQuery.data;
      if (!plan) throw new Error("剧季计划不存在");
      return api.runDramaSeasonAutomation(projectId, plan.id);
    },
    onSuccess: () => {
      toast("自动化工作流已完成：剧本、任务与连续性资产候选已准备。", "success");
      invalidate();
    },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const candidatesQuery = useQuery({ queryKey: ["drama-asset-candidates", projectId, planQuery.data?.id], queryFn: () => api.listDramaAssetCandidates(projectId, planQuery.data!.id), enabled: Boolean(planQuery.data?.id) });
  const saveCandidateMutation = useMutation({
    mutationFn: (candidateId: string) => api.saveDramaAssetCandidate(projectId, planQuery.data!.id, candidateId),
    onSuccess: (candidate) => {
      toast(`“${candidate.name}”已保存为待审批资源；请到连续性资料库补充参考图或音色并审批。`, "success");
      queryClient.invalidateQueries({ queryKey: ["drama-asset-candidates", projectId] });
      queryClient.invalidateQueries({ queryKey: ["drama-characters", projectId] });
      queryClient.invalidateQueries({ queryKey: ["drama-locations", projectId] });
      queryClient.invalidateQueries({ queryKey: ["drama-props", projectId] });
    },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const saveSelectedCandidatesMutation = useMutation({
    mutationFn: async (candidateIds: string[]) => {
      const results = await Promise.allSettled(
        candidateIds.map((candidateId) => api.saveDramaAssetCandidate(projectId, planQuery.data!.id, candidateId)),
      );
      const failed = results.filter((result) => result.status === "rejected");
      if (failed.length) {
        const first = failed[0] as PromiseRejectedResult;
        throw new Error(`已保存 ${results.length - failed.length} 项；${failed.length} 项失败：${first.reason?.message || "请稍后重试"}`);
      }
      return results.length;
    },
    onSuccess: async (count) => {
      setSelectedCandidateIds(new Set());
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["drama-asset-candidates", projectId] }),
        queryClient.invalidateQueries({ queryKey: ["drama-characters", projectId] }),
        queryClient.invalidateQueries({ queryKey: ["drama-locations", projectId] }),
        queryClient.invalidateQueries({ queryKey: ["drama-props", projectId] }),
      ]);
      toast(`已批量保存 ${count} 项待审批资源。`, "success");
    },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const qualityQuery = useQuery({ queryKey: ["drama-season-quality", projectId, planQuery.data?.id], queryFn: () => api.getDramaSeasonQualityReport(projectId, planQuery.data!.id), enabled: Boolean(planQuery.data?.id) });
  const exceptionsQuery = useQuery({ queryKey: ["drama-continuity-exceptions", projectId, planQuery.data?.id], queryFn: () => api.listDramaContinuityExceptions(projectId, planQuery.data!.id), enabled: Boolean(planQuery.data?.id) });
  const productionTasksQuery = useQuery({ queryKey: ["project-tasks", projectId], queryFn: () => api.listProjectTasks(projectId) });
  const revisionsQuery = useQuery({ queryKey: ["drama-episode-revisions", projectId, planQuery.data?.id, editingEpisodeId], queryFn: () => api.listDramaEpisodeRevisions(projectId, planQuery.data!.id, editingEpisodeId!), enabled: Boolean(planQuery.data?.id && editingEpisodeId) });
  const saveEpisodeMutation = useMutation({
    mutationFn: (episode: { id: string; revision: number }) => {
      const plan = planQuery.data;
      if (!plan) throw new Error("剧季计划不存在");
      return api.updateDramaSeasonEpisode(projectId, plan.id, episode.id, { title: draftTitle.trim(), script_text: draftScript.trim(), opening_continuity: draftOpeningContinuity.trim(), expected_revision: episode.revision });
    },
    onSuccess: () => { setEditingEpisodeId(null); toast("分集草案已保存。", "success"); invalidate(); },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const approveEpisodeMutation = useMutation({
    mutationFn: (episodeId: string) => {
      const plan = planQuery.data;
      if (!plan) throw new Error("剧季计划不存在");
      return api.approveDramaSeasonEpisode(projectId, plan.id, episodeId);
    },
    onSuccess: () => { toast("分集草案已确认。", "success"); invalidate(); },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const approveAllMutation = useMutation({
    mutationFn: () => {
      const plan = planQuery.data;
      if (!plan) throw new Error("剧季计划不存在");
      return api.approveAllDramaSeasonEpisodes(projectId, plan.id);
    },
    onSuccess: () => { toast("全部分集草案已确认。", "success"); invalidate(); },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const createProductionMutation = useMutation({
    mutationFn: () => api.createDramaSeasonProductionTasks(projectId, planQuery.data!.id),
    onSuccess: (tasks) => toast(`已准备 ${tasks.length} 个分集生产任务。`, "success"),
    onError: (error: Error) => toast(error.message, "error"),
  });
  const startEpisodeProductionMutation = useMutation({
    mutationFn: ({ episodeId, restart }: { episodeId: string; restart: boolean }) => api.startDramaEpisodeProductionJob(projectId, planQuery.data!.id, episodeId, restart),
    onSuccess: (job) => {
      toast(`已启动本集生产作业：${job.id}。`, "success");
      queryClient.invalidateQueries({ queryKey: ["project-tasks", projectId] });
    },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const createExceptionMutation = useMutation({
    mutationFn: (episodeNumber: number) => api.createDramaContinuityException(projectId, planQuery.data!.id, { issue_key: `continuity:${episodeNumber}`, reason: exceptionReason.trim(), episode_numbers: [episodeNumber] }),
    onSuccess: () => {
      setExceptionReason("");
      toast("连续性例外已记录并纳入交付审计。", "success");
      queryClient.invalidateQueries({ queryKey: ["drama-season-quality", projectId] });
      queryClient.invalidateQueries({ queryKey: ["drama-continuity-exceptions", projectId] });
    },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const regenerateEpisodeMutation = useMutation({
    mutationFn: ({ episode, scope }: { episode: { id: string; revision: number }; scope: "current" | "affected" }) => {
      const plan = planQuery.data;
      if (!plan) throw new Error("剧季计划不存在");
      return api.regenerateDramaEpisode(projectId, plan.id, episode.id, episode.revision, scope);
    },
    onSuccess: () => {
      toast("当前集已重生成，请检查并再次确认。", "success");
      invalidate();
    },
    onError: (error: Error) => toast(error.message, "error"),
  });
  const impactMutation = useMutation({
    mutationFn: (episodeId: string) => api.getDramaEpisodeImpact(projectId, planQuery.data!.id, episodeId),
    onSuccess: (impact) => setImpactMessage(`将影响第 ${impact.affected_episode_numbers.join("、")} 集、${impact.affected_candidate_ids.length} 个资产、${impact.affected_task_ids.length} 个任务${impact.requires_reapproval ? "；保存后需重新确认" : ""}。`),
    onError: (error: Error) => toast(error.message, "error"),
  });
  const restoreRevisionMutation = useMutation({ mutationFn: (revisionId: string) => api.restoreDramaEpisodeRevision(projectId, planQuery.data!.id, editingEpisodeId!, revisionId), onSuccess: () => { toast("已恢复历史版本，需重新确认。", "success"); invalidate(); }, onError: (error: Error) => toast(error.message, "error") });
  React.useEffect(() => {
    if (editingEpisodeId && planQuery.data) impactMutation.mutate(editingEpisodeId);
  }, [editingEpisodeId]);
  const plan = planQuery.data;

  if (planQuery.isLoading) return <p className="text-sm text-muted-foreground">正在载入剧季计划…</p>;
  if (planQuery.isError) return (
    <Card>
      <CardHeader><CardTitle>无法载入剧季计划</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">请检查后端服务后重试。</p>
        <Button type="button" variant="outline" onClick={() => planQuery.refetch()}>重新载入</Button>
      </CardContent>
    </Card>
  );
  if (!plan) return (
    <Card>
      <CardHeader><CardTitle>创建剧季计划</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm leading-6 text-muted-foreground">可先让 AI 生成可编辑的剧情设想；确认后，系统才会生成完整分集剧本、钩子承接和生产任务。不会自动生成媒体。</p>
        <label className="block space-y-1.5 text-sm font-medium"><span>主题或灵感（可选）</span><Input value={topic} onChange={(event) => setTopic(event.target.value)} placeholder="例如：历史悬疑、古墓失踪案、真假皇子" /></label>
        <label className="block space-y-1.5 text-sm font-medium"><span>题材（可选）</span><Input value={genre} onChange={(event) => setGenre(event.target.value)} placeholder="例如：都市悬疑" /></label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1.5 text-sm font-medium"><span>目标集数</span><Input type="number" min={1} max={100} value={episodeCount} onChange={(event) => setEpisodeCount(Number(event.target.value))} /></label>
          <label className="block space-y-1.5 text-sm font-medium"><span>单集时长（秒）</span><Input type="number" min={15} max={3600} value={episodeDuration || ""} onChange={(event) => setEpisodeDuration(event.target.value === "" ? 0 : Number(event.target.value))} onBlur={() => setEpisodeDuration(safeEpisodeDuration)} /></label>
        </div>
        <div className="rounded-xl border border-dashed border-primary/35 bg-primary/5 p-3"><div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm leading-5 text-muted-foreground">AI 只会生成一份可编辑剧情设想，不会保存计划或启动剧本、素材、媒体生产。</p><Button type="button" variant="outline" className="gap-2" disabled={premiseDraftMutation.isPending} onClick={() => premiseDraftMutation.mutate()}><Sparkles aria-hidden="true" className="h-4 w-4" />{premiseDraftMutation.isPending ? "生成剧情设想中…" : "AI 生成剧情设想"}</Button></div></div>
        <label className="block space-y-1.5 text-sm font-medium"><span>剧情设想</span><Textarea value={premise} onChange={(event) => setPremise(event.target.value)} rows={5} placeholder="主角是谁、想达成什么、会遇到什么阻碍？" /></label>
        <Button type="button" className="gap-2" disabled={!premise.trim() || createMutation.isPending} onClick={() => createMutation.mutate()}><Sparkles aria-hidden="true" className="h-4 w-4" />{createMutation.isPending ? "自动生成中…" : "AI 自动生成剧季"}</Button>
      </CardContent>
    </Card>
  );

  const actionButtons = plan.status === "draft" ? [
    { action: "pause" as const, label: "暂停", icon: Pause },
    { action: "terminate" as const, label: "终止", icon: Square },
  ] : plan.status === "paused" ? [
    { action: "resume" as const, label: "继续", icon: Play },
    { action: "terminate" as const, label: "终止", icon: Square },
  ] : plan.status === "ready_for_script" ? [
    { action: "pause" as const, label: "暂停", icon: Pause },
    { action: "terminate" as const, label: "终止", icon: Square },
  ] : [];

  return <div className="space-y-4">
    {qualityQuery.data && !qualityQuery.data.ready_for_delivery && <p className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-900">交付检查未通过：{qualityQuery.data.issues.join("；")}</p>}
    {qualityQuery.data?.ready_for_delivery && <p className="rounded-md border border-green-200 bg-green-50 p-3 text-sm text-green-900">交付检查通过，可进入生产或交付。</p>}
    {qualityQuery.data?.issues.map((issue) => { const match = /^第 (\d+) 集缺少上一集结尾钩子的剧情承接$/.exec(issue); return match ? <div key={issue} className="flex flex-wrap gap-2 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm"><span>{issue}</span><Input className="max-w-xs" value={exceptionReason} onChange={(event) => setExceptionReason(event.target.value)} placeholder="填写确认例外的原因" /><Button size="sm" disabled={!exceptionReason.trim() || createExceptionMutation.isPending} onClick={() => createExceptionMutation.mutate(Number(match[1]))}>确认例外</Button></div> : null; })}
    {exceptionsQuery.data?.length ? <p className="text-xs text-muted-foreground">已确认连续性例外：{exceptionsQuery.data.map((item) => `第 ${item.episode_numbers.join("、")} 集（${item.reason}）`).join("；")}</p> : null}
    {candidatesQuery.data?.length ? (() => {
      const drafts = candidatesQuery.data.filter((candidate) => candidate.status === "draft");
      const allDraftsSelected = drafts.length > 0 && drafts.every((candidate) => selectedCandidateIds.has(candidate.id));
      const toggleCandidate = (candidateId: string) => setSelectedCandidateIds((current) => {
        const next = new Set(current);
        next.has(candidateId) ? next.delete(candidateId) : next.add(candidateId);
        return next;
      });
      return <Card><CardHeader><CardTitle>连续性资产候选</CardTitle></CardHeader><CardContent className="space-y-3"><p className="text-sm text-muted-foreground">AI 仅根据已确认剧本生成候选，不会自动写入资料库。批量保存的资源仍为待审批，已审批资源不会被覆盖。</p>{drafts.length ? <div className="flex flex-wrap items-center gap-2 rounded border bg-muted/30 p-2"><label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={allDraftsSelected} onChange={() => setSelectedCandidateIds(allDraftsSelected ? new Set() : new Set(drafts.map((candidate) => candidate.id)))} />全选待确认项</label><Button size="sm" disabled={!selectedCandidateIds.size || saveSelectedCandidatesMutation.isPending} onClick={() => saveSelectedCandidatesMutation.mutate([...selectedCandidateIds])}>{saveSelectedCandidatesMutation.isPending ? "批量保存中…" : `批量保存为待审批资源（${selectedCandidateIds.size}）`}</Button></div> : null}<ul className="space-y-2 text-sm">{candidatesQuery.data.map((candidate) => <li key={candidate.id} className="rounded border p-3"><div className="flex flex-wrap items-center justify-between gap-2"><div className="flex items-center gap-2">{candidate.status === "draft" ? <input aria-label={`选择${candidate.name}`} type="checkbox" checked={selectedCandidateIds.has(candidate.id)} onChange={() => toggleCandidate(candidate.id)} /> : null}<div><span className="font-medium">{candidate.kind === "character" ? "人物" : candidate.kind === "location" ? "地点" : "道具"} · {candidate.name}</span><span className="ml-2 text-muted-foreground">第 {candidate.episode_numbers.join("、")} 集 · {candidate.status === "protected" ? "已审批资源保护" : candidate.status === "approved" ? "已审批" : candidate.status === "pending_approval" ? "已保存，待审批" : "待人工确认"}</span></div></div>{candidate.status === "draft" && <Button size="sm" disabled={saveCandidateMutation.isPending || saveSelectedCandidatesMutation.isPending} onClick={() => saveCandidateMutation.mutate(candidate.id)}>保存为待审批资源</Button>}</div><p className="mt-1 text-muted-foreground">{candidate.description}</p><p className="mt-1 text-xs text-muted-foreground">证据：{candidate.evidence.join("；") || "无"}</p></li>)}</ul></CardContent></Card>;
    })() : null}
    {productionTasksQuery.data?.filter((task) => task.detail.type === "drama").length ? <Card><CardHeader><CardTitle>分集生产队列</CardTitle></CardHeader><CardContent className="space-y-2 text-sm text-muted-foreground"><p>每集均需由用户明确点击“生成本集”；不会批量入队。失败、取消或已完成的集数，可由用户选择重新生成。</p><ul className="space-y-1">{productionTasksQuery.data.filter((task) => task.detail.type === "drama").sort((left, right) => Number(left.detail.episode_number) - Number(right.detail.episode_number)).map((task) => { const episode = plan.episodes.find((item) => item.episode_number === Number(task.detail.episode_number)); const active = task.latest_job && ["queued", "running", "retrying"].includes(task.latest_job.status); const restart = Boolean(task.latest_job && ["failed", "cancelled", "completed"].includes(task.latest_job.status)); return <li key={task.id} className="flex flex-wrap items-center gap-2 rounded border p-2">第 {String(task.detail.episode_number)} 集 · {task.production_status}{task.latest_job ? ` · 作业 ${task.latest_job.status}${task.latest_job.error_message ? `：${task.latest_job.error_message}` : ""}` : " · 尚未启动"}{!active && episode ? <Button size="sm" disabled={startEpisodeProductionMutation.isPending} onClick={() => startEpisodeProductionMutation.mutate({ episodeId: episode.id, restart })}>{restart ? "重新生成本集" : "生成本集"}</Button> : null}</li>; })}</ul></CardContent></Card> : null}
    {editingEpisodeId && revisionsQuery.data?.length ? <Card><CardHeader><CardTitle>历史版本</CardTitle></CardHeader><CardContent className="flex flex-wrap gap-2">{revisionsQuery.data.map((revision) => <Button key={revision.id} size="sm" variant="outline" disabled={restoreRevisionMutation.isPending} onClick={() => restoreRevisionMutation.mutate(revision.id)}>恢复 v{revision.revision}</Button>)}</CardContent></Card> : null}
    {(impactMessage || impactMutation.isPending) && <p className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">{impactMutation.isPending ? "正在分析修改影响…" : impactMessage}</p>}
    {editingEpisodeId && plan.episodes.find((episode) => episode.id === editingEpisodeId) ? <div className="flex flex-wrap gap-2"><Button type="button" variant="outline" disabled={regenerateEpisodeMutation.isPending} onClick={() => { const episode = plan.episodes.find((item) => item.id === editingEpisodeId); if (episode) regenerateEpisodeMutation.mutate({ episode, scope: "current" }); }}>{regenerateEpisodeMutation.isPending ? "重生成中…" : "重生成当前集"}</Button><Button type="button" variant="outline" disabled={regenerateEpisodeMutation.isPending} onClick={() => { const episode = plan.episodes.find((item) => item.id === editingEpisodeId); if (episode) regenerateEpisodeMutation.mutate({ episode, scope: "affected" }); }}>重生成受影响集</Button></div> : null}
    {plan.episodes.every((episode) => episode.status === "approved") && <Button type="button" disabled={createProductionMutation.isPending} onClick={() => createProductionMutation.mutate()}>{createProductionMutation.isPending ? "准备中…" : "创建生产任务"}</Button>}
    <Card>
      <CardHeader><div className="flex flex-wrap items-center justify-between gap-3"><div><CardTitle>剧季自动化</CardTitle><p className="mt-1 text-sm text-muted-foreground">{plan.episode_count} 集 · 单集约 {plan.episode_duration_seconds} 秒 · {plan.aspect_ratio}</p></div><Badge variant={plan.status === "terminated" ? "destructive" : plan.status === "paused" ? "warning" : "info"}>{statusLabels[plan.status]}</Badge></div></CardHeader>
      <CardContent className="space-y-4"><p className="rounded-lg bg-muted p-3 text-sm leading-6">{plan.premise}</p>{plan.genre && <p className="text-sm text-muted-foreground">题材：{plan.genre}</p>}<p className="text-xs leading-5 text-muted-foreground">工作流依次生成并确认剧本、准备任务、提取连续性资产候选；暂停或终止会在当前步骤完成后阻止后续步骤，媒体生成仍须由用户逐集点击。</p><div className="flex flex-wrap gap-2">{(plan.status === "draft" || plan.status === "ready_for_script") && <Button type="button" disabled={generateMutation.isPending} onClick={() => generateMutation.mutate()}>{generateMutation.isPending ? "自动化执行中…" : "启动自动化工作流"}</Button>}{actionButtons.map(({ action, label, icon: Icon }) => <Button key={action} type="button" variant={action === "terminate" ? "destructive" : action === "pause" ? "outline" : "default"} disabled={controlMutation.isPending} onClick={() => controlMutation.mutate(action)} className="gap-1.5"><Icon aria-hidden="true" className="h-4 w-4" />{label}</Button>)}</div>{candidatesQuery.data?.length ? <p className="text-xs text-muted-foreground">已提取 {candidatesQuery.data.length} 项候选；受保护项不会覆盖已审批资源。</p> : null}</CardContent>
    </Card>
    <Card>
      <CardHeader><CardTitle>分集状态</CardTitle></CardHeader>
      <CardContent>
        <div className="mb-3"><Button size="sm" variant="outline" disabled={approveAllMutation.isPending || !plan.episodes.some((episode) => episode.script_text && episode.status !== "approved")} onClick={() => approveAllMutation.mutate()}>{approveAllMutation.isPending ? "确认中…" : "全部确认"}</Button></div>
        <ol className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {plan.episodes.map((episode) => <li key={episode.id} className="rounded-lg border border-border p-3 text-sm">
            <div className="font-medium">第 {episode.episode_number} 集 · {episode.title || "等待 AI 剧本生成"}</div>
            <div className="mt-1 text-xs text-muted-foreground">{episode.core_conflict || "尚未生成核心冲突"} · {episode.status}</div>
            {episode.episode_number > 1 && <p className="mt-2 rounded bg-muted px-2 py-1 text-xs leading-5 text-muted-foreground">承接上一集钩子：{episode.opening_continuity || "将在生成剧本时自动补齐"}</p>}
            {editingEpisodeId === episode.id ? <div className="mt-3 space-y-2">
              <Input value={draftTitle} onChange={(event) => setDraftTitle(event.target.value)} />
              {episode.episode_number > 1 && <Textarea rows={3} value={draftOpeningContinuity} onChange={(event) => setDraftOpeningContinuity(event.target.value)} placeholder="自动生成的上一集钩子承接" />}
              <Textarea rows={6} value={draftScript} onChange={(event) => setDraftScript(event.target.value)} />
              <div className="flex gap-2"><Button size="sm" disabled={!draftTitle.trim() || !draftScript.trim() || (episode.episode_number > 1 && !draftOpeningContinuity.trim()) || saveEpisodeMutation.isPending} onClick={() => saveEpisodeMutation.mutate(episode)}>保存</Button><Button size="sm" variant="outline" onClick={() => setEditingEpisodeId(null)}>取消</Button></div>
            </div> : <>
              <p className="mt-2 line-clamp-3 text-xs text-muted-foreground">{episode.script_text || "尚未生成剧本"}</p>
              {episode.script_text && <div className="mt-3 flex gap-2"><Button size="sm" variant="outline" onClick={() => { setEditingEpisodeId(episode.id); setDraftTitle(episode.title); setDraftScript(episode.script_text); setDraftOpeningContinuity(episode.opening_continuity); }}>编辑</Button>{episode.status !== "approved" && <Button size="sm" disabled={approveEpisodeMutation.isPending} onClick={() => approveEpisodeMutation.mutate(episode.id)}>确认</Button>}</div>}
            </>}
          </li>)}
        </ol>
      </CardContent>
    </Card>
  </div>;
}
