import { ChangeEvent, useState } from "react";
import { ArrowRight, FlaskConical, Play, Plus, RotateCcw, Trash2, Upload, Wrench } from "lucide-react";

export const DEFAULT_SANDBOX_FILES: Record<string, string> = {
  "docker-compose.yml": `version: "3.9"
services:
  api-gateway:
    image: acme/api-gateway:2.4.0
    environment:
      ORDER_SERVICE_URL: http://order-service:8080
      TLS_ENABLED: "false"
  order-service:
    image: acme/order-service:3.1.0
    environment:
      LISTEN_PORT: "8080"
      TLS_ENABLED: "false"
      ORDERS_TOPIC: orders.placed.v1
      DB_WRITE_TABLES: orders
  payment-worker:
    image: acme/payment-worker:2.0.3
    environment:
      CONSUME_ORDERS_TOPIC: orders.placed.v1
      DB_WRITE_TABLES: payments,orders
`,
  "k8s/base/configmap.yaml": `apiVersion: v1
kind: ConfigMap
metadata:
  name: api-gateway-config
data:
  ORDER_SERVICE_URL: https://order-service:8443
  TLS_ENABLED: "true"
---
apiVersion: v1
kind: ConfigMap
metadata:
  name: order-service-config
data:
  LISTEN_PORT: "8443"
  TLS_ENABLED: "true"
`,
  "k8s/overlays/prod/patch-config.yaml": `apiVersion: v1
kind: ConfigMap
metadata:
  name: order-service-config
data:
  LISTEN_PORT: "8080"
  TLS_ENABLED: "false"
`,
  ".env.prod": `ORDER_SERVICE__ORDERS_TOPIC=orders.placed.v2
PAYMENT_WORKER__CONSUME_ORDERS_TOPIC=orders.placed.v1
ORDER_SERVICE__LOG_LEVEL=DEBUG
`,
};

interface SandboxViewProps {
  files: Record<string, string>;
  activeEnv: string;
  isSandboxActive: boolean;
  running: boolean;
  error: string | null;
  findingsCount: number;
  onChangeFiles: (next: Record<string, string>) => void;
  onAnalyze: (targetFiles?: Record<string, string>) => Promise<void>;
  onResetToStore: () => void;
  onOpenGraph: () => void;
}

const TRANSITION_CTL =
  "transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#38bdf8]";

export default function SandboxView({
  files,
  activeEnv,
  isSandboxActive,
  running,
  error,
  findingsCount,
  onChangeFiles,
  onAnalyze,
  onResetToStore,
  onOpenGraph,
}: SandboxViewProps) {
  const fileNames = Object.keys(files);
  const [activeFile, setActiveFile] = useState<string>(fileNames[0] || "docker-compose.yml");
  const [newPath, setNewPath] = useState("");

  const currentFile = files[activeFile] !== undefined ? activeFile : fileNames[0] || "";

  const handleAddFile = () => {
    const cleaned = newPath.trim().replace(/^\/+/, "");
    if (!cleaned || files[cleaned] !== undefined) return;
    const next = { ...files, [cleaned]: "" };
    onChangeFiles(next);
    setActiveFile(cleaned);
    setNewPath("");
  };

  const handleDeleteFile = (path: string) => {
    if (fileNames.length <= 1) return;
    const next = { ...files };
    delete next[path];
    onChangeFiles(next);
    if (currentFile === path) {
      setActiveFile(Object.keys(next)[0]);
    }
  };

  const handleUpload = async (evt: ChangeEvent<HTMLInputElement>) => {
    const picked = evt.target.files;
    if (!picked || picked.length === 0) return;
    const next = { ...files };
    let firstAdded = "";
    for (const file of Array.from(picked)) {
      const rel = (file.webkitRelativePath || file.name).replace(/^[^/]+\//, "");
      const name = file.webkitRelativePath ? rel || file.name : file.name;
      next[name] = await file.text();
      if (!firstAdded) firstAdded = name;
    }
    onChangeFiles(next);
    if (firstAdded) setActiveFile(firstAdded);
    evt.target.value = "";
  };

  const handleFixTlsBug = () => {
    const patchKey = "k8s/overlays/prod/patch-config.yaml";
    const existing = files[patchKey] || "";
    const fixed = existing
      .replace(/LISTEN_PORT:\s*["']?8080["']?/g, 'LISTEN_PORT: "8443"')
      .replace(/TLS_ENABLED:\s*["']?false["']?/g, 'TLS_ENABLED: "true"');
    const next = { ...files, [patchKey]: fixed };
    onChangeFiles(next);
    setActiveFile(patchKey);
    void onAnalyze(next);
  };

  const handleLoadBrokenSample = () => {
    const next = { ...DEFAULT_SANDBOX_FILES };
    onChangeFiles(next);
    setActiveFile("k8s/overlays/prod/patch-config.yaml");
    void onAnalyze(next);
  };

  return (
    <div className="flex h-full flex-col overflow-hidden bg-[#141415] text-xs">
      <div className="flex min-h-11 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[#ededed]/[0.08] px-4 py-2">
        <div className="flex items-center gap-2 text-[13px] font-medium text-[#ededed]">
          <FlaskConical className="h-4 w-4 text-[#38bdf8]" strokeWidth={1.5} />
          <span>Try your own configs</span>
          <span className="font-mono text-xs font-normal text-[#85858b]">
            ephemeral Relate :memory: ({activeEnv})
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleFixTlsBug}
            disabled={running}
            className={`inline-flex h-8 items-center gap-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20 disabled:opacity-50 ${TRANSITION_CTL}`}
          >
            <Wrench className="h-3.5 w-3.5" strokeWidth={1.5} />
            Fix TLS bug
          </button>

          <button
            onClick={handleLoadBrokenSample}
            disabled={running}
            className={`inline-flex h-8 items-center gap-1.5 rounded-lg border border-[#ededed]/[0.08] bg-[#19191b] px-3 text-xs text-[#a1a1a6] hover:bg-[#232325] hover:text-[#ededed] ${TRANSITION_CTL}`}
          >
            <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.5} />
            Reset sample
          </button>

          <label
            className={`inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-[#ededed]/[0.08] bg-[#19191b] px-3 text-xs text-[#a1a1a6] hover:bg-[#232325] hover:text-[#ededed] ${TRANSITION_CTL}`}
          >
            <Upload className="h-3.5 w-3.5" strokeWidth={1.5} />
            Upload files
            <input type="file" multiple onChange={(e) => void handleUpload(e)} className="hidden" />
          </label>

          {isSandboxActive && (
            <button
              onClick={onResetToStore}
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg border border-[#ededed]/[0.08] bg-[#19191b] px-3 text-xs text-[#a1a1a6] hover:bg-[#232325] hover:text-[#ededed] ${TRANSITION_CTL}`}
            >
              Back to acme-commerce.rl
            </button>
          )}

          <button
            onClick={() => void onAnalyze()}
            disabled={running}
            className={`inline-flex h-8 items-center gap-1.5 rounded-lg bg-[#38bdf8] px-3 text-xs font-medium text-[#09090b] hover:bg-[#7dd3fc] disabled:opacity-50 ${TRANSITION_CTL}`}
          >
            <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
            {running ? "Analyzing..." : "Analyze in Relate"}
          </button>
        </div>
      </div>

      {error && (
        <div className="mx-4 mt-3 rounded-lg border border-[#e5484d]/30 bg-[#e5484d]/10 px-3 py-2 text-xs text-[#fca5a5]">
          {error}
        </div>
      )}

      {isSandboxActive && !error && (
        <div className="mx-4 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#38bdf8]/25 bg-[#38bdf8]/10 px-3 py-2 text-xs text-[#bae6fd]">
          <span>
            Live <code className="font-mono">:memory:</code> Relate graph active —{" "}
            <strong>{findingsCount}</strong> finding{findingsCount === 1 ? "" : "s"} detected in{" "}
            <code className="font-mono">{activeEnv}</code>.
          </span>
          <button
            onClick={onOpenGraph}
            className="inline-flex items-center gap-1 font-medium text-white underline-offset-2 hover:underline"
          >
            Inspect in Graph <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div className="flex min-h-0 flex-1 overflow-hidden p-4 pt-3">
        <div className="flex w-60 shrink-0 flex-col overflow-hidden rounded-l-xl border border-[#ededed]/[0.08] bg-[#0f0f10]">
          <div className="border-b border-[#ededed]/[0.08] px-3 py-2 text-[11px] font-medium uppercase tracking-wider text-[#85858b]">
            Config files ({fileNames.length})
          </div>
          <div className="flex-1 space-y-1 overflow-y-auto p-2">
            {fileNames.map((name) => {
              const selected = currentFile === name;
              return (
                <div
                  key={name}
                  className={`group flex items-center justify-between rounded-lg px-2.5 py-1.5 font-mono text-[11px] ${
                    selected
                      ? "bg-[#232325] text-[#ededed]"
                      : "text-[#85858b] hover:bg-[#19191b] hover:text-[#ededed]"
                  }`}
                >
                  <button
                    onClick={() => setActiveFile(name)}
                    className="min-w-0 flex-1 truncate text-left"
                    title={name}
                  >
                    {name}
                  </button>
                  {fileNames.length > 1 && (
                    <button
                      onClick={() => handleDeleteFile(name)}
                      title="Remove file"
                      className="ml-1 opacity-0 transition-opacity group-hover:opacity-100 hover:text-[#e5484d]"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  )}
                </div>
              );
            })}
          </div>
          <div className="flex gap-1 border-t border-[#ededed]/[0.08] p-2">
            <input
              value={newPath}
              onChange={(e) => setNewPath(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleAddFile()}
              placeholder="e.g. .env.staging"
              className="min-w-0 flex-1 rounded-md border border-[#ededed]/[0.08] bg-[#141415] px-2 py-1 font-mono text-[11px] text-[#ededed] placeholder:text-[#55555b] focus:border-[#38bdf8] focus:outline-none"
            />
            <button
              onClick={handleAddFile}
              title="Add config file"
              className="rounded-md border border-[#ededed]/[0.08] bg-[#19191b] p-1 text-[#a1a1a6] hover:text-[#ededed]"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <div className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-r-xl border border-l-0 border-[#ededed]/[0.08] bg-[#19191b]">
          <div className="flex items-center justify-between border-b border-[#ededed]/[0.08] px-3 py-2 font-mono text-[11px] text-[#a1a1a6]">
            <span>{currentFile}</span>
            <span className="text-[#85858b]">Edit YAML / .env / .tf / .sql then click Analyze</span>
          </div>
          <textarea
            value={files[currentFile] ?? ""}
            onChange={(e) => onChangeFiles({ ...files, [currentFile]: e.target.value })}
            spellCheck={false}
            className="flex-1 resize-none bg-[#141415] p-3 font-mono text-xs leading-5 text-[#ededed] focus:outline-none"
          />
        </div>
      </div>
    </div>
  );
}
