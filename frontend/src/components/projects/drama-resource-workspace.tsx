"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  MapPin,
  Package,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
  Upload,
  Users,
} from "lucide-react";

import { api } from "@/lib/api-client";
import type {
  Asset,
  DramaCharacter,
  DramaLocation,
  DramaProp,
  VoiceInfo,
} from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  Dialog,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { IconButton } from "@/components/ui/icon-button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";

type ResourceKind = "character" | "location" | "prop";
type DramaResource = DramaCharacter | DramaLocation | DramaProp;
const CUSTOM_VOICE_VALUE = "__custom_voice_id__";

const specs = {
  character: { label: "人物", plural: "人物", icon: Users },
  location: { label: "地点", plural: "地点", icon: MapPin },
  prop: { label: "道具", plural: "道具", icon: Package },
} as const;

function notesOf(item: DramaResource) {
  if ("appearance_rules" in item) return String(item.appearance_rules?.notes || "");
  return String(item.continuity_data?.notes || "");
}

function descriptionOf(item: DramaResource) {
  if ("visual_description" in item) return item.visual_description;
  return item.description;
}

function referenceAssetIdOf(item: DramaResource) {
  if ("appearance_rules" in item) return String(item.appearance_rules?.reference_asset_id || "");
  return String(item.continuity_data?.reference_asset_id || "");
}

function voiceProfileOf(item: DramaResource) {
  if (!("appearance_rules" in item)) return { voiceId: "", speed: "1", delivery: "", emotion: "", emotionScale: "4" };
  const profile = item.appearance_rules?.voice_profile;
  return {
    voiceId: String(item.voice_id || profile?.voice_id || ""),
    speed: String(profile?.speed ?? 1),
    delivery: String(profile?.delivery || ""),
    emotion: String(profile?.emotion || ""),
    emotionScale: String(profile?.emotion_scale ?? 4),
  };
}

function characterContinuityOf(item: DramaResource) {
  if (!("appearance_rules" in item)) return { identityAnchor: "", ageStage: "" };
  return {
    identityAnchor: String(item.appearance_rules?.identity_anchor || ""),
    ageStage: String(item.appearance_rules?.age_stage || ""),
  };
}

export function DramaResourceWorkspace({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [editor, setEditor] = React.useState<{
    kind: ResourceKind;
    item?: DramaResource;
  } | null>(null);
  const [deleteTarget, setDeleteTarget] = React.useState<{
    kind: ResourceKind;
    item: DramaResource;
  } | null>(null);
  const [name, setName] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [continuityNotes, setContinuityNotes] = React.useState("");
  const [wardrobeNotes, setWardrobeNotes] = React.useState("");
  const [voiceId, setVoiceId] = React.useState("");
  const [isCustomVoice, setIsCustomVoice] = React.useState(false);
  const [voiceSpeed, setVoiceSpeed] = React.useState("1");
  const [voiceDelivery, setVoiceDelivery] = React.useState("");
  const [voiceEmotion, setVoiceEmotion] = React.useState("");
  const [voiceEmotionScale, setVoiceEmotionScale] = React.useState("4");
  const [identityAnchor, setIdentityAnchor] = React.useState("");
  const [ageStage, setAgeStage] = React.useState("");
  const [referenceAssetId, setReferenceAssetId] = React.useState("");
  const [uploadError, setUploadError] = React.useState("");
  const referenceFileInputRef = React.useRef<HTMLInputElement>(null);
  const editorSessionRef = React.useRef(0);

  const characters = useQuery({
    queryKey: ["drama-characters", projectId],
    queryFn: () => api.listDramaCharacters(projectId),
  });
  const locations = useQuery({
    queryKey: ["drama-locations", projectId],
    queryFn: () => api.listDramaLocations(projectId),
  });
  const props = useQuery({
    queryKey: ["drama-props", projectId],
    queryFn: () => api.listDramaProps(projectId),
  });
  const assets = useQuery({
    queryKey: ["assets", projectId, "drama-reference"],
    queryFn: () => api.listAssets(projectId, "image"),
  });
  const voices = useQuery({
    queryKey: ["voices", "active"],
    queryFn: () => api.listVoices(true),
    staleTime: 5 * 60 * 1000,
  });
  const assetQueryKey = ["assets", projectId, "drama-reference"] as const;

  const clearUploadState = () => {
    setUploadError("");
    if (referenceFileInputRef.current) {
      referenceFileInputRef.current.value = "";
    }
  };

  const uploadMutation = useMutation({
    mutationFn: ({ file }: { file: File; editorSession: number }) =>
      api.uploadAsset(file, "image", projectId),
    onSuccess: (asset, variables) => {
      queryClient.setQueryData<Asset[]>(assetQueryKey, (current = []) => [
        asset,
        ...current.filter((item) => item.id !== asset.id),
      ]);
      if (variables.editorSession === editorSessionRef.current) {
        setReferenceAssetId(asset.id);
        setUploadError("");
        toast("参考图上传成功，已自动选中。", "success");
      } else {
        toast("参考图上传成功，已加入项目图片。", "success");
      }
    },
    onError: (_error, variables) => {
      const message = "上传参考图失败，请稍后重试。";
      if (variables.editorSession === editorSessionRef.current) {
        setUploadError(message);
      }
      toast(message, "error");
    },
    onSettled: () => {
      if (referenceFileInputRef.current) {
        referenceFileInputRef.current.value = "";
      }
    },
  });

  const handleReferenceFileChange = (
    event: React.ChangeEvent<HTMLInputElement>,
  ) => {
    const file = event.target.files?.[0];
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setUploadError("请选择图片文件。支持常见图片格式。");
      event.target.value = "";
      return;
    }
    setUploadError("");
    uploadMutation.mutate({
      file,
      editorSession: editorSessionRef.current,
    });
  };

  const groups: Array<{ kind: ResourceKind; items: DramaResource[] }> = [
    { kind: "character", items: characters.data || [] },
    { kind: "location", items: locations.data || [] },
    { kind: "prop", items: props.data || [] },
  ];
  const total = groups.reduce((sum, group) => sum + group.items.length, 0);
  const approved = groups.reduce(
    (sum, group) => sum + group.items.filter((item) => item.approval_status === "approved").length,
    0,
  );
  const pendingApproval = total - approved;

  const invalidate = (kind: ResourceKind) =>
    queryClient.invalidateQueries({ queryKey: [`drama-${kind === "character" ? "characters" : kind === "location" ? "locations" : "props"}`, projectId] });

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!editor) throw new Error("未选择资源类型");
      const common = { name: name.trim() };
      const payload = editor.kind === "character"
        ? {
            ...common,
            description: description.trim(),
            appearance_rules: {
              notes: continuityNotes.trim(),
              reference_asset_id: referenceAssetId || null,
              identity_anchor: identityAnchor.trim(),
              age_stage: ageStage.trim(),
              voice_profile: {
                voice_id: voiceId.trim() || null,
                speed: Number(voiceSpeed) || 1,
                delivery: voiceDelivery.trim(),
                emotion: voiceEmotion || null,
                emotion_scale: Number(voiceEmotionScale) || 4,
              },
            },
            wardrobe_rules: { notes: wardrobeNotes.trim() },
            voice_id: voiceId.trim() || null,
          }
        : editor.kind === "location"
          ? {
              ...common,
              visual_description: description.trim(),
              continuity_data: { notes: continuityNotes.trim(), reference_asset_id: referenceAssetId || null },
            }
          : {
              ...common,
              description: description.trim(),
              continuity_data: { notes: continuityNotes.trim(), reference_asset_id: referenceAssetId || null },
            };
      if (editor.item) {
        if (editor.kind === "character") return api.updateDramaCharacter(projectId, editor.item.id, payload);
        if (editor.kind === "location") return api.updateDramaLocation(projectId, editor.item.id, payload);
        return api.updateDramaProp(projectId, editor.item.id, payload);
      }
      if (editor.kind === "character") return api.createDramaCharacter(projectId, payload);
      if (editor.kind === "location") return api.createDramaLocation(projectId, payload);
      return api.createDramaProp(projectId, payload);
    },
    onSuccess: () => {
      if (editor) invalidate(editor.kind);
      toast(`${editor?.item ? "修改" : "创建"}成功，请确认连续性设定后审批。`, "success");
      clearUploadState();
      setEditor(null);
    },
    onError: (error: Error) => toast(error.message, "error"),
  });

  const draftMutation = useMutation({
    mutationFn: () => {
      if (!editor) throw new Error("未选择资源类型");
      return api.generateDramaResourceDraft(projectId, {
        kind: editor.kind,
        name: name.trim(),
        existing_description: description.trim(),
      });
    },
    onSuccess: (draft) => {
      setDescription(draft.description);
      setContinuityNotes(draft.continuity_notes);
      if (editor?.kind === "character") {
        setWardrobeNotes(draft.wardrobe_notes);
        setVoiceDelivery(draft.voice_delivery);
      }
      toast("AI 草稿已填入，可继续人工修改后保存。", "success");
    },
    onError: (error: Error) => toast(`生成草稿失败：${error.message}`, "error"),
  });

  const approveMutation = useMutation({
    mutationFn: async ({ kind, id }: { kind: ResourceKind; id: string }) => {
      if (kind === "character") return api.approveDramaCharacter(projectId, id);
      if (kind === "location") return api.approveDramaLocation(projectId, id);
      return api.approveDramaProp(projectId, id);
    },
    onSuccess: (_, variables) => {
      invalidate(variables.kind);
      queryClient.invalidateQueries({ queryKey: ["drama-asset-candidates", projectId] });
      toast("连续性设定已审批。", "success");
    },
    onError: (error: Error) => toast(error.message, "error"),
  });

  const approveAllMutation = useMutation({
    mutationFn: () => api.approveAllDramaResources(projectId),
    onSuccess: (result) => {
      for (const group of groups) invalidate(group.kind);
      queryClient.invalidateQueries({ queryKey: ["drama-asset-candidates", projectId] });
      toast(
        result.approved_count > 0
          ? `已一键审批 ${result.approved_count} 项连续性资源。`
          : "没有待审批的连续性资源。",
        "success",
      );
    },
    onError: (error: Error) => toast(error.message, "error"),
  });

  const missingReferenceResourceIds = groups
    .flatMap((group) => group.items)
    .filter((item) => !referenceAssetIdOf(item))
    .map((item) => item.id);
  const generateReferencesMutation = useMutation({
    mutationFn: () => api.generateDramaReferenceImages(projectId, missingReferenceResourceIds),
    onSuccess: (results) => {
      for (const group of groups) invalidate(group.kind);
      queryClient.invalidateQueries({ queryKey: assetQueryKey });
      const generated = results.filter((item) => item.status === "generated").length;
      const failed = results.filter((item) => item.status === "failed");
      toast(
        failed.length
          ? `已生成 ${generated} 张参考图；${failed.length} 项失败，请查看模型调用日志。`
          : `已生成 ${generated} 张参考图，资源已转为待审批。`,
        failed.length ? "error" : "success",
      );
    },
    onError: (error: Error) => toast(`生成参考图失败：${error.message}`, "error"),
  });

  const deleteMutation = useMutation({
    mutationFn: async ({ kind, id }: { kind: ResourceKind; id: string }) => {
      if (kind === "character") return api.deleteDramaCharacter(projectId, id);
      if (kind === "location") return api.deleteDramaLocation(projectId, id);
      return api.deleteDramaProp(projectId, id);
    },
    onSuccess: (_, variables) => {
      invalidate(variables.kind);
      toast("资源已删除。", "success");
    },
    onError: (error: Error) => toast(error.message, "error"),
  });

  const openEditor = (kind: ResourceKind, item?: DramaResource) => {
    editorSessionRef.current += 1;
    clearUploadState();
    setName(item?.name || "");
    setDescription(item ? descriptionOf(item) : "");
    setContinuityNotes(item ? notesOf(item) : "");
    setWardrobeNotes(item && "wardrobe_rules" in item ? String(item.wardrobe_rules?.notes || "") : "");
    const voiceProfile = item ? voiceProfileOf(item) : { voiceId: "", speed: "1", delivery: "", emotion: "", emotionScale: "4" };
    setVoiceId(voiceProfile.voiceId);
    setIsCustomVoice(Boolean(voiceProfile.voiceId) && !(voices.data || []).some((voice) => voice.id === voiceProfile.voiceId));
    setVoiceSpeed(voiceProfile.speed);
    setVoiceDelivery(voiceProfile.delivery);
    setVoiceEmotion(voiceProfile.emotion);
    setVoiceEmotionScale(voiceProfile.emotionScale);
    const characterContinuity = item ? characterContinuityOf(item) : { identityAnchor: "", ageStage: "" };
    setIdentityAnchor(characterContinuity.identityAnchor);
    setAgeStage(characterContinuity.ageStage);
    setReferenceAssetId(item ? referenceAssetIdOf(item) : "");
    setEditor({ kind, item });
  };

  const closeEditor = () => {
    editorSessionRef.current += 1;
    clearUploadState();
    setEditor(null);
  };

  const selectedReferenceAsset = (assets.data || []).find(
    (asset) => asset.id === referenceAssetId,
  );
  React.useEffect(() => {
    if (!editor?.item || !voiceId || !voices.data) return;
    setIsCustomVoice(!voices.data.some((voice) => voice.id === voiceId));
  }, [editor?.item, voiceId, voices.data]);
  const referenceDescriptionIds = `${uploadError ? "reference-upload-error " : ""}reference-image-help`;

  return (
    <div className="space-y-5">
      <div className="overflow-hidden rounded-2xl border border-border bg-card">
        <div className="grid gap-5 p-5 sm:p-6 lg:grid-cols-[1fr_auto] lg:items-end">
          <div className="max-w-2xl space-y-2">
            <p className="text-xs font-semibold tracking-[0.18em] text-primary">短剧连续性设定</p>
            <h2 className="text-xl font-semibold tracking-tight sm:text-2xl">连续性资料库</h2>
            <p className="text-sm leading-6 text-muted-foreground">
              先锁定角色外观、常驻场景和关键道具，再创建剧集。已审批设定会随任务写入配置快照，避免跨镜头漂移。
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-3">
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="min-h-9 gap-1.5"
              disabled={missingReferenceResourceIds.length === 0 || generateReferencesMutation.isPending}
              onClick={() => generateReferencesMutation.mutate()}
            >
              <Sparkles aria-hidden="true" className="h-4 w-4" />
              {generateReferencesMutation.isPending
                ? "正在生成参考图…"
                : `AI 生成参考图（${missingReferenceResourceIds.length}）`}
            </Button>
            <Button
              type="button"
              size="sm"
              className="min-h-9 gap-1.5"
              disabled={pendingApproval === 0 || approveAllMutation.isPending}
              onClick={() => approveAllMutation.mutate()}
            >
              <Check aria-hidden="true" className="h-4 w-4" />
              {approveAllMutation.isPending ? "正在审批…" : `一键审批待审批资源（${pendingApproval}）`}
            </Button>
            <div className="grid grid-cols-2 gap-2 rounded-xl border border-border bg-muted/35 p-3 text-center">
              <div className="min-w-24"><div className="text-xl font-semibold tabular-nums">{total}</div><div className="text-xs text-muted-foreground">资源总数</div></div>
              <div className="min-w-24 border-l border-border"><div className="text-xl font-semibold tabular-nums">{approved}/{total}</div><div className="text-xs text-muted-foreground">已审批</div></div>
            </div>
          </div>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        {groups.map(({ kind, items }) => {
          const spec = specs[kind];
          const Icon = spec.icon;
          return (
            <section key={kind} aria-labelledby={`drama-${kind}-heading`} className="min-w-0 space-y-3">
              <div className="flex min-h-11 items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-primary/20 bg-primary/10 text-primary"><Icon aria-hidden="true" className="h-4 w-4" /></span>
                  <div><h3 id={`drama-${kind}-heading`} className="font-semibold">{spec.plural}</h3><p className="text-xs text-muted-foreground">{items.filter((item) => item.approval_status === "approved").length}/{items.length} 已审批</p></div>
                </div>
                <Button type="button" variant="outline" size="sm" className="min-h-9 gap-1.5" onClick={() => openEditor(kind)}><Plus aria-hidden="true" className="h-4 w-4" />新增</Button>
              </div>
              {items.length === 0 ? (
                <EmptyState icon={Icon} title={`还没有${spec.label}`} description={`添加第一条${spec.label}设定，作为后续剧集的连续性基准。`} />
              ) : (
                <div className="space-y-3">
                  {items.map((item) => (
                    <Card key={item.id} className="overflow-hidden">
                      <CardHeader className="p-4 pb-2">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0"><CardTitle className="truncate text-base">{item.name}</CardTitle><span className={`mt-1.5 inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs ${item.approval_status === "approved" ? "border-success/30 bg-success/10 text-success" : "border-warning/30 bg-warning/10 text-warning"}`}>{item.approval_status === "approved" && <Check aria-hidden="true" className="h-3 w-3" />}{item.approval_status === "approved" ? "已审批" : "待审批"}</span></div>
                          <div className="flex gap-1">
                            <IconButton label={`编辑${spec.label} ${item.name}`} variant="ghost" className="h-9 w-9" onClick={() => openEditor(kind, item)}><Pencil aria-hidden="true" className="h-4 w-4" /></IconButton>
                            <IconButton label={`删除${spec.label} ${item.name}`} variant="ghost" className="h-9 w-9 text-destructive" onClick={() => setDeleteTarget({ kind, item })}><Trash2 aria-hidden="true" className="h-4 w-4" /></IconButton>
                          </div>
                        </div>
                      </CardHeader>
                      <CardContent className="space-y-3 p-4 pt-2">
                        <p className="line-clamp-3 text-sm leading-6 text-muted-foreground">{descriptionOf(item) || "暂无描述"}</p>
                        <p className="text-xs text-muted-foreground">{referenceAssetIdOf(item) ? "已绑定参考图" : "未绑定参考图"}</p>
                        {kind === "character" && <p className="text-xs text-muted-foreground">{(item as DramaCharacter).voice_id ? `音色：${(item as DramaCharacter).voice_id}` : "未配置角色音色"}</p>}
                        {item.approval_status !== "approved" && <Button type="button" size="sm" className="w-full min-h-9 gap-1.5" disabled={approveMutation.isPending} onClick={() => approveMutation.mutate({ kind, id: item.id })}><Check aria-hidden="true" className="h-4 w-4" />确认并审批</Button>}
                      </CardContent>
                    </Card>
                  ))}
                </div>
              )}
            </section>
          );
        })}
      </div>

      <Dialog open={Boolean(editor)} onOpenChange={(open) => !open && closeEditor()}>
        <DialogHeader>
          <DialogTitle>
            {editor?.item ? "编辑" : "新增"}
            {editor ? specs[editor.kind].label : "资源"}
          </DialogTitle>
          <DialogDescription>
            保存后状态会回到待审批，审批后的版本才会进入新的配置快照。
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <label className="block space-y-1.5 text-sm font-medium"><span>名称</span><Input value={name} onChange={(event) => setName(event.target.value)} placeholder={editor?.kind === "character" ? "例如：林夏" : editor?.kind === "location" ? "例如：旧城区咖啡馆" : "例如：银色怀表"} autoFocus /></label>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-dashed border-primary/35 bg-primary/5 p-3">
            <p className="text-sm leading-5 text-muted-foreground">AI 会基于名称与当前描述补齐可编辑的连续性草稿，不会自动保存或覆盖已审批版本。</p>
            <Button type="button" variant="outline" size="sm" className="min-h-9 gap-1.5" disabled={!name.trim() || draftMutation.isPending} onClick={() => draftMutation.mutate()}><Sparkles aria-hidden="true" className="h-4 w-4" />{draftMutation.isPending ? "正在生成…" : "AI 生成草稿"}</Button>
          </div>
          <label className="block space-y-1.5 text-sm font-medium"><span>{editor?.kind === "location" ? "视觉描述" : "设定描述"}</span><Textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={4} placeholder="写清不可漂移的识别特征、质感与叙事用途。" /></label>
          <label className="block space-y-1.5 text-sm font-medium"><span>连续性备注</span><Textarea value={continuityNotes} onChange={(event) => setContinuityNotes(event.target.value)} rows={3} placeholder="例如：左右位置、损耗状态、昼夜变化等。" /></label>
          <div className="space-y-2">
            <label
              htmlFor="drama-reference-asset"
              className="block text-sm font-medium"
            >
              选择已有图片
            </label>
            <Select
              id="drama-reference-asset"
              value={referenceAssetId}
              aria-describedby={referenceDescriptionIds}
              onChange={(event) => {
                setReferenceAssetId(event.target.value);
                setUploadError("");
              }}
            >
              <option value="">不使用参考图</option>
              {(assets.data || []).map((asset) => (
                <option key={asset.id} value={asset.id}>
                  {asset.file_name}
                </option>
              ))}
            </Select>
            <input
              ref={referenceFileInputRef}
              type="file"
              accept="image/*"
              hidden
              aria-label="上传参考图"
              aria-describedby={referenceDescriptionIds}
              onChange={handleReferenceFileChange}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                className="min-h-11 gap-2"
                disabled={uploadMutation.isPending}
                aria-describedby={referenceDescriptionIds}
                onClick={() => referenceFileInputRef.current?.click()}
              >
                <Upload aria-hidden="true" className="h-4 w-4" />
                {uploadMutation.isPending ? "正在上传…" : "上传参考图"}
              </Button>
              {selectedReferenceAsset && (
                <span className="min-w-0 truncate text-sm text-foreground">
                  已选择：{selectedReferenceAsset.file_name}
                </span>
              )}
            </div>
            {uploadError && (
              <p
                id="reference-upload-error"
                role="alert"
                aria-live="polite"
                className="text-sm text-destructive"
              >
                {uploadError}
              </p>
            )}
            <p
              id="reference-image-help"
              className="text-xs font-normal text-muted-foreground"
            >
              用于约束关键帧与逐镜图生视频；未选择时不会退回纯文本生成视频。
            </p>
          </div>
          {editor?.kind === "character" && <label className="block space-y-1.5 text-sm font-medium"><span>服装规则</span><Textarea value={wardrobeNotes} onChange={(event) => setWardrobeNotes(event.target.value)} rows={3} placeholder="常服、场景换装和不可变化的配饰。" /></label>}
          {editor?.kind === "character" && <div className="grid gap-3 sm:grid-cols-2">
            <label className="block space-y-1.5 text-sm font-medium"><span>人物身份锚点</span><Input value={identityAnchor} onChange={(event) => setIdentityAnchor(event.target.value)} placeholder="例如：林夏，独立记者" /></label>
            <label className="block space-y-1.5 text-sm font-medium"><span>年龄阶段</span><Input value={ageStage} onChange={(event) => setAgeStage(event.target.value)} placeholder="例如：24 岁、大学毕业初期" /></label>
          </div>}
          {editor?.kind === "character" && <div className="space-y-3 rounded-xl border border-border bg-muted/30 p-3">
            <div><p className="text-sm font-medium">角色配音</p><p className="text-xs leading-5 text-muted-foreground">每位人物必须配置独立音色；生产时会按对白逐句生成独立声轨。</p></div>
            <label className="block space-y-1.5 text-sm font-medium"><span>选择音色</span><Select value={isCustomVoice ? CUSTOM_VOICE_VALUE : voiceId} onChange={(event) => {
              const next = event.target.value;
              if (next === CUSTOM_VOICE_VALUE) {
                setIsCustomVoice(true);
                return;
              }
              setIsCustomVoice(false);
              setVoiceId(next);
            }} disabled={voices.isLoading}>
              <option value="">{voices.isLoading ? "正在加载音色…" : "请选择角色音色"}</option>
              {(voices.data || []).map((voice: VoiceInfo) => <option key={voice.id} value={voice.id}>{voice.name} · {voice.gender} · {voice.locale}</option>)}
              {isCustomVoice && voiceId && <option value={CUSTOM_VOICE_VALUE}>当前自定义：{voiceId}</option>}
              <option value={CUSTOM_VOICE_VALUE}>输入自定义音色 ID…</option>
            </Select></label>
            {isCustomVoice && <label className="block space-y-1.5 text-sm font-medium"><span>自定义音色 ID</span><Input value={voiceId} onChange={(event) => setVoiceId(event.target.value)} placeholder="例如 zh-CN-YunxiNeural" /></label>}
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block space-y-1.5 text-sm font-medium"><span>语速</span><Input type="number" min="0.5" max="2" step="0.05" value={voiceSpeed} onChange={(event) => setVoiceSpeed(event.target.value)} /></label>
              <label className="block space-y-1.5 text-sm font-medium"><span>角色声线说明</span><Input value={voiceDelivery} onChange={(event) => setVoiceDelivery(event.target.value)} placeholder="例如：沉稳、低声、克制" /></label>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block space-y-1.5 text-sm font-medium"><span>情感偏好</span><Select value={voiceEmotion} onChange={(event) => setVoiceEmotion(event.target.value)}>
                <option value="">不指定（按台词与声线）</option>
                <option value="happy">愉悦</option><option value="sad">悲伤</option><option value="angry">愤怒</option>
                <option value="surprised">惊讶</option><option value="fear">恐惧</option><option value="excited">兴奋</option>
                <option value="depressed">低落</option><option value="coldness">冷静</option>
              </Select></label>
              <label className="block space-y-1.5 text-sm font-medium"><span>情感强度（1–5）</span><Input type="number" min="1" max="5" step="1" value={voiceEmotionScale} onChange={(event) => setVoiceEmotionScale(event.target.value)} disabled={!voiceEmotion} /></label>
            </div>
            <p className="text-xs leading-5 text-muted-foreground">情感参数由豆包语音支持；其他语音服务会保留角色音色与语速，并在生产日志中标注未应用原因。</p>
          </div>}
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={closeEditor}>
            取消
          </Button>
          <Button
            type="button"
            disabled={
              !name.trim() ||
              saveMutation.isPending ||
              uploadMutation.isPending
            }
            onClick={() => saveMutation.mutate()}
          >
            {saveMutation.isPending ? "保存中…" : "保存为待审批"}
          </Button>
        </DialogFooter>
      </Dialog>

      <ConfirmDialog open={Boolean(deleteTarget)} onOpenChange={(open) => !open && setDeleteTarget(null)} title={`删除${deleteTarget ? specs[deleteTarget.kind].label : "资源"}？`} description="已被剧集或分镜引用的资源不会被删除。此操作不可撤销。" confirmLabel="删除" variant="destructive" onConfirm={async () => { if (!deleteTarget) return; await deleteMutation.mutateAsync({ kind: deleteTarget.kind, id: deleteTarget.item.id }); setDeleteTarget(null); }} />
    </div>
  );
}
