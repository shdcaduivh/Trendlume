"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, Bot, Clock3, RefreshCw, Workflow } from "lucide-react";
import { api } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageContainer, PageHeader } from "@/components/ui/page-shell";
import { Select } from "@/components/ui/field";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { formatDate } from "@/lib/utils";

const STEP_LABELS: Record<string, string> = {
  research: "资料研究",
  script: "剧本生成",
  storyboard: "分镜规划",
  assets: "视觉素材",
  voice: "配音",
  subtitles: "字幕",
  composition: "视频合成",
  export: "交付导出",
};

function Tone({ value }: { value: string }) {
  const good = ["success", "completed", "reused", "valid"].includes(value);
  const bad = ["failure", "failed", "cancelled", "invalid"].includes(value);
  return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${good ? "bg-emerald-500/10 text-emerald-700" : bad ? "bg-destructive/10 text-destructive" : "bg-secondary text-muted-foreground"}`}>{value}</span>;
}

export default function ObservabilityPage() {
  const [tab, setTab] = React.useState<"model" | "workflow">("model");
  const [status, setStatus] = React.useState("all");
  const modelQuery = useQuery({
    queryKey: ["model-call-logs", status],
    queryFn: () => api.listModelCallLogs({ status }),
    enabled: tab === "model",
    refetchInterval: 5000,
  });
  const workflowQuery = useQuery({
    queryKey: ["workflow-step-logs", status],
    queryFn: () => api.listWorkflowStepLogs({ status }),
    enabled: tab === "workflow",
    refetchInterval: 3000,
  });
  const activeQuery = tab === "model" ? modelQuery : workflowQuery;

  return (
    <PageContainer width="wide" className="space-y-5">
      <PageHeader
        title="执行日志"
        description="查看模型调用和工作流每一步的状态、耗时、重试与错误摘要；请求内容、响应内容和密钥均不会显示。"
        actions={<Button variant="outline" size="sm" className="gap-1.5" onClick={() => activeQuery.refetch()}><RefreshCw className="h-3.5 w-3.5" />刷新</Button>}
      />

      <Card>
        <CardContent className="flex flex-wrap items-center gap-3 py-4">
          <Tabs value={tab} onValueChange={(value) => { setTab(value as "model" | "workflow"); setStatus("all"); }}>
            <TabsList>
              <TabsTrigger value="model" className="gap-1.5"><Bot className="h-4 w-4" />模型调用</TabsTrigger>
              <TabsTrigger value="workflow" className="gap-1.5"><Workflow className="h-4 w-4" />工作流步骤</TabsTrigger>
            </TabsList>
          </Tabs>
          <Select value={status} onChange={(event) => setStatus(event.target.value)} className="h-9 w-36">
            <option value="all">全部状态</option>
            {tab === "model" ? <><option value="success">成功</option><option value="failure">失败</option></> : <><option value="running">运行中</option><option value="completed">已完成</option><option value="failed">失败</option><option value="reused">已复用</option></>}
          </Select>
          <span className="text-sm text-muted-foreground">共 {activeQuery.data?.total || 0} 条</span>
        </CardContent>
      </Card>

      {activeQuery.isLoading ? <Card><CardContent className="py-12 text-center text-muted-foreground">正在加载执行记录…</CardContent></Card> : null}
      {activeQuery.isError ? <Card><CardContent className="py-12 text-center text-destructive">读取日志失败，请刷新重试。</CardContent></Card> : null}

      {tab === "model" && modelQuery.data ? (
        modelQuery.data.items.length ? <Card>
          <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Activity className="h-4 w-4" />模型调用记录</CardTitle><CardDescription>仅保留脱敏元数据、指纹和长度，不保存提示词或模型原始回复。</CardDescription></CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-sm"><thead className="border-b text-left text-muted-foreground"><tr><th className="pb-3 font-medium">时间</th><th className="pb-3 font-medium">用途</th><th className="pb-3 font-medium">模型</th><th className="pb-3 font-medium">状态</th><th className="pb-3 font-medium">耗时</th><th className="pb-3 font-medium">输入 / 输出</th><th className="pb-3 font-medium">诊断</th></tr></thead><tbody>
              {modelQuery.data.items.map((item) => <tr className="border-b last:border-0" key={item.id}><td className="py-3 pr-4 whitespace-nowrap">{formatDate(item.created_at)}</td><td className="py-3 pr-4"><div>{item.prompt_id}</div><div className="text-xs text-muted-foreground">v{item.prompt_version} · {item.mode}</div></td><td className="py-3 pr-4"><div>{item.provider}</div><div className="text-xs text-muted-foreground">{item.model || "未报告模型"}</div></td><td className="py-3 pr-4"><Tone value={item.status} /></td><td className="py-3 pr-4 whitespace-nowrap">{item.latency_ms} ms</td><td className="py-3 pr-4">{item.input_chars} / {item.output_chars ?? "—"} 字符</td><td className="max-w-xs py-3 text-xs text-muted-foreground">{item.error_summary || (item.repair_count || item.fallback_count ? `修复 ${item.repair_count}，回退 ${item.fallback_count}` : "—")}</td></tr>)}
            </tbody></table>
          </CardContent>
        </Card> : <EmptyState icon={Bot} title="尚无模型调用记录" description="开始生成剧本、分镜或连续性资料后，安全的调用元数据会自动出现在这里。" />
      ) : null}

      {tab === "workflow" && workflowQuery.data ? (
        workflowQuery.data.items.length ? <Card>
          <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Clock3 className="h-4 w-4" />步骤执行记录</CardTitle><CardDescription>按 Job 保存研究、剧本、分镜、素材、配音、渲染和导出步骤的可追溯结果。</CardDescription></CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-sm"><thead className="border-b text-left text-muted-foreground"><tr><th className="pb-3 font-medium">时间</th><th className="pb-3 font-medium">任务 / 步骤</th><th className="pb-3 font-medium">状态</th><th className="pb-3 font-medium">耗时</th><th className="pb-3 font-medium">尝试</th><th className="pb-3 font-medium">产物</th><th className="pb-3 font-medium">异常 / 警告</th></tr></thead><tbody>
              {workflowQuery.data.items.map((item) => <tr className="border-b last:border-0" key={item.id}><td className="py-3 pr-4 whitespace-nowrap">{formatDate(item.started_at)}</td><td className="py-3 pr-4"><div>{STEP_LABELS[item.step_key] || item.step_key}</div><div className="max-w-48 truncate text-xs text-muted-foreground">{item.task_title || item.task_id}{item.unit_key ? ` · ${item.unit_key}` : ""}</div></td><td className="py-3 pr-4"><div className="flex gap-1"><Tone value={item.status} />{item.validity !== "valid" ? <Tone value={item.validity} /> : null}</div></td><td className="py-3 pr-4 whitespace-nowrap">{item.duration_ms == null ? "运行中" : `${item.duration_ms} ms`}</td><td className="py-3 pr-4">#{item.attempt}{item.reused_from_id ? "（复用）" : ""}</td><td className="py-3 pr-4">{item.artifact_count} 个</td><td className="max-w-xs py-3 text-xs text-muted-foreground">{item.error_message || item.warning || "—"}</td></tr>)}
            </tbody></table>
          </CardContent>
        </Card> : <EmptyState icon={Workflow} title="尚无工作流步骤记录" description="创建生产 Job 后，每个执行步骤会自动记录在这里。" />
      ) : null}
    </PageContainer>
  );
}
