import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, FlaskConical, GitCompare, Network, ShieldCheck, Terminal, Workflow } from "lucide-react";
import {
  AnalyzeResponse,
  BlastRow,
  DriftRow,
  Finding,
  ProvenanceRow,
  ServiceConfigRow,
  SummaryResponse,
  TopologyResponse,
  api,
} from "./api";
import CypherDrawer from "./components/CypherDrawer";
import GraphExplorer from "./components/GraphExplorer";
import MermaidView from "./components/MermaidView";
import ProvenanceDrawer from "./components/ProvenanceDrawer";
import SandboxView, { DEFAULT_SANDBOX_FILES } from "./components/SandboxView";

type Tab = "graph" | "mermaid" | "drift" | "cypher" | "sandbox";

const TRANSITION_BTN =
  "transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#38bdf8]";

export default function App() {
  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [env, setEnv] = useState("prod");
  const [tab, setTab] = useState<Tab>("graph");
  const [topology, setTopology] = useState<TopologyResponse | null>(null);
  const [mermaidCode, setMermaidCode] = useState("");
  const [driftRows, setDriftRows] = useState<DriftRow[]>([]);

  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);
  const [selectedNode, setSelectedNode] = useState<{ id: string; label: string } | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [configs, setConfigs] = useState<ServiceConfigRow[]>([]);
  const [provenance, setProvenance] = useState<ProvenanceRow[]>([]);
  const [blastRadius, setBlastRadius] = useState<BlastRow[]>([]);
  const [executedCypher, setExecutedCypher] = useState<Record<string, string>>({});

  const [sandboxFiles, setSandboxFiles] = useState<Record<string, string>>(DEFAULT_SANDBOX_FILES);
  const [sandboxData, setSandboxData] = useState<AnalyzeResponse | null>(null);
  const [sandboxRunning, setSandboxRunning] = useState(false);
  const [sandboxError, setSandboxError] = useState<string | null>(null);

  const loadStoreBase = useCallback(async () => {
    const [s, d] = await Promise.all([
      api.summary(),
      api.drift("staging", "prod").catch(() => ({ cypher: "", rows: [] as DriftRow[] })),
    ]);
    setSummary(s);
    setDriftRows(d.rows);
    if (s.environments.length > 0 && !s.environments.includes(env)) {
      setEnv(s.environments[0]);
    }
  }, [env]);

  useEffect(() => {
    void loadStoreBase();
  }, []);

  useEffect(() => {
    if (sandboxData) return;
    api.topology(env).then((t) => {
      setTopology(t);
      setExecutedCypher(t.cypher || {});
    });
    api.mermaid(env).then((m) => setMermaidCode(m.mermaid));
  }, [env, sandboxData]);

  const applySandboxResult = useCallback((res: AnalyzeResponse) => {
    setSandboxData(res);
    setSummary(res.summary);
    setTopology(res.topology);
    setMermaidCode(res.mermaid);
    setDriftRows(res.drift);
    setExecutedCypher(res.topology.cypher || {});
    setSelectedFindingId(null);
    setSelectedNode(null);
    setSelectedKey(null);
    setConfigs([]);
    setProvenance([]);
    setBlastRadius([]);
    if (res.active_env) {
      setEnv(res.active_env);
    }
  }, []);

  const handleAnalyzeSandbox = useCallback(
    async (overrideFiles?: Record<string, string>, targetEnv?: string) => {
      const filesToRun = overrideFiles || sandboxFiles;
      const envToRun = targetEnv || env || "prod";
      setSandboxRunning(true);
      setSandboxError(null);
      try {
        const res = await api.analyze(filesToRun, envToRun);
        applySandboxResult(res);
      } catch (err) {
        setSandboxError(err instanceof Error ? err.message : String(err));
      } finally {
        setSandboxRunning(false);
      }
    },
    [sandboxFiles, env, applySandboxResult]
  );

  const handleResetToStore = useCallback(async () => {
    setSandboxData(null);
    setSandboxError(null);
    setSelectedFindingId(null);
    setSelectedNode(null);
    setSelectedKey(null);
    setConfigs([]);
    setProvenance([]);
    setBlastRadius([]);
    await loadStoreBase();
  }, [loadStoreBase]);

  const handleSelectKey = useCallback(
    async (service: string, key: string, targetEnv: string) => {
      const activeEnv = targetEnv === "all" ? "prod" : targetEnv;
      setSelectedKey(key);
      if (sandboxData) {
        setProvenance(sandboxData.provenance[`${service}:${key}`] || []);
        return;
      }
      const res = await api.provenance(service, key, activeEnv);
      setProvenance(res.rows);
      setExecutedCypher((prev) => ({ ...prev, provenance: res.cypher }));
    },
    [sandboxData]
  );

  const handleSelectNode = useCallback(
    async (nodeId: string, label: string, preferredKey?: string) => {
      const activeEnv = env === "all" ? "prod" : env;
      setSelectedNode({ id: nodeId, label });
      setProvenance([]);
      setSelectedKey(null);

      if (sandboxData) {
        const svcCfgs = label === "Service" ? sandboxData.service_configs[nodeId] || [] : [];
        setConfigs(svcCfgs);
        setBlastRadius(sandboxData.blast_radius[nodeId] || []);
        const autoKey =
          preferredKey && svcCfgs.some((r) => r.key === preferredKey)
            ? preferredKey
            : svcCfgs[0]?.key;
        if (autoKey && label === "Service") {
          setSelectedKey(autoKey);
          setProvenance(sandboxData.provenance[`${nodeId}:${autoKey}`] || []);
        }
        return;
      }

      const [cfgRes, blastRes] = await Promise.all([
        label === "Service"
          ? api.serviceConfigs(nodeId, activeEnv)
          : Promise.resolve({ cypher: "", rows: [] }),
        api.blastRadius(nodeId),
      ]);

      setConfigs(cfgRes.rows);
      setBlastRadius(blastRes.rows);
      setExecutedCypher((prev) => ({
        ...prev,
        ...(cfgRes.cypher ? { service_configs: cfgRes.cypher } : {}),
        blast_radius: blastRes.cypher,
      }));

      const autoKey =
        preferredKey && cfgRes.rows.some((r) => r.key === preferredKey)
          ? preferredKey
          : cfgRes.rows[0]?.key;
      if (autoKey && label === "Service") {
        await handleSelectKey(nodeId, autoKey, activeEnv);
      }
    },
    [env, handleSelectKey, sandboxData]
  );

  const handleSelectFinding = async (f: Finding) => {
    setSelectedFindingId(f.id);
    setTab("graph");
    if (f.category === "tls_port_mismatch" && f.entities.length >= 2) {
      await handleSelectNode(f.entities[1], "Service", "TLS_ENABLED");
    } else if (f.category === "timeout_inversion" && f.entities.length >= 1) {
      await handleSelectNode(f.entities[0], "Service", "AUTH_TIMEOUT_MS");
    } else if (f.category === "orphan_consumer" && f.entities.length >= 1) {
      await handleSelectNode(f.entities[0], "Service", "CONSUME_ORDERS_TOPIC");
    } else if (f.category === "prod_debug_logging" && f.entities.length >= 1) {
      await handleSelectNode(f.entities[0], "Service", "LOG_LEVEL");
    } else if (f.category === "shared_secret" && f.entities.length >= 1) {
      await handleSelectNode(f.entities[0], "Secret");
    } else if (f.category === "dual_writer_table" && f.entities.length >= 1) {
      await handleSelectNode(f.entities[0], "Table");
    }
  };

  const sevMeta = (sev: Finding["severity"]) => {
    if (sev === "critical") {
      return { dot: "bg-[#e5484d]", text: "text-[#e5484d]", label: "Critical" };
    }
    if (sev === "high") {
      return { dot: "bg-[#d99b26]", text: "text-[#d99b26]", label: "High" };
    }
    return { dot: "bg-[#85858b]", text: "text-[#a1a1a6]", label: "Medium" };
  };

  const findingsCount = topology?.findings.length ?? summary?.findings_total ?? 0;

  return (
    <div className="flex min-h-screen flex-col bg-[#141415] text-[#ededed] lg:h-screen lg:overflow-hidden">
      <header className="flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-4 border-b border-[#ededed]/[0.08] bg-[#0f0f10] px-4 py-2">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2 text-base font-medium text-[#ededed]">
            <ShieldCheck className="h-4 w-4 text-[#38bdf8]" strokeWidth={1.5} />
            <span>DriftGraph</span>
          </div>

          <span
            className={`rounded-md border px-2 py-0.5 font-mono text-[11px] ${
              sandboxData
                ? "border-[#38bdf8]/40 bg-[#38bdf8]/10 text-[#7dd3fc]"
                : "border-[#ededed]/[0.08] bg-[#19191b] text-[#85858b]"
            }`}
          >
            {sandboxData ? ":memory: sandbox" : "acme-commerce.rl"}
          </span>

          {sandboxData && (
            <button
              onClick={() => void handleResetToStore()}
              className="text-xs text-[#85858b] underline-offset-2 hover:text-[#ededed] hover:underline"
            >
              Reset
            </button>
          )}

          {summary && (
            <div className="hidden items-center gap-3 border-l border-[#ededed]/[0.08] pl-4 font-mono text-xs tabular-nums text-[#85858b] md:flex">
              <span>{summary.counts.services} services</span>
              <span aria-hidden="true">·</span>
              <span>{summary.counts.config_keys} keys</span>
              <span aria-hidden="true">·</span>
              <span>{summary.counts.assignments} assignments</span>
              <span aria-hidden="true">·</span>
              <span className="inline-flex items-center gap-2 text-[#ededed]">
                <span className={`h-1.5 w-1.5 rounded-full ${findingsCount > 0 ? "bg-[#e5484d]" : "bg-emerald-400"}`} />
                {findingsCount} findings
              </span>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <div className="flex items-center gap-2">
            <label htmlFor="env-select" className="text-[#85858b]">
              Env
            </label>
            <select
              id="env-select"
              value={env}
              onChange={(e) => {
                const nextEnv = e.target.value;
                setEnv(nextEnv);
                if (sandboxData) {
                  void handleAnalyzeSandbox(undefined, nextEnv);
                }
              }}
              className="h-8 rounded-lg border border-[#ededed]/[0.1] bg-[#19191b] px-3 font-mono text-xs leading-8 text-[#ededed] transition-colors duration-150 ease-out hover:border-[#ededed]/[0.18] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#38bdf8]"
            >
              {(summary?.environments || ["prod", "staging"]).map((e) => (
                <option key={e} value={e}>
                  {e}
                </option>
              ))}
              <option value="all">all</option>
            </select>
          </div>

          <nav
            aria-label="Workspace views"
            className="flex items-center gap-1 rounded-xl border border-[#ededed]/[0.08] bg-[#141415] p-1"
          >
            {[
              { id: "graph" as Tab, label: "Graph", icon: Network },
              { id: "mermaid" as Tab, label: "Mermaid", icon: Workflow },
              { id: "drift" as Tab, label: "Env Drift", icon: GitCompare },
              { id: "cypher" as Tab, label: "Cypher", icon: Terminal },
              { id: "sandbox" as Tab, label: "Try Configs", icon: FlaskConical },
            ].map(({ id, label, icon: Icon }) => {
              const active = tab === id;
              return (
                <button
                  key={id}
                  onClick={() => setTab(id)}
                  className={`inline-flex h-8 items-center gap-2 rounded-lg px-3 text-[13px] font-medium ${TRANSITION_BTN} ${
                    active
                      ? "bg-[#232325] text-[#ededed] shadow-[inset_0_1px_0_rgba(255,255,255,0.1)]"
                      : "text-[#85858b] hover:text-[#ededed]"
                  }`}
                >
                  <Icon className="h-4 w-4" strokeWidth={1.5} />
                  <span>{label}</span>
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      <div className="flex flex-1 flex-col lg:min-h-0 lg:flex-row lg:overflow-hidden">
        <aside className="w-full shrink-0 border-b border-[#ededed]/[0.08] bg-[#0f0f10] p-3 lg:w-[272px] lg:overflow-y-auto lg:border-b-0 lg:border-r">
          <div className="mb-3 flex items-center justify-between px-1 text-xs font-medium text-[#a1a1a6]">
            <span className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
              <span>Findings</span>
            </span>
            <span className="font-mono tabular-nums text-[#85858b]">
              {topology?.findings.length ?? 0}
            </span>
          </div>

          <div className="space-y-2">
            {(topology?.findings || []).length === 0 ? (
              <div className="rounded-lg border border-emerald-500/20 bg-emerald-500/10 p-3 text-xs text-emerald-300">
                Zero misconvergence issues detected in {env}.
              </div>
            ) : (
              (topology?.findings || []).map((f) => {
                const meta = sevMeta(f.severity);
                const isSelected = selectedFindingId === f.id;
                return (
                  <button
                    key={f.id}
                    onClick={() => void handleSelectFinding(f)}
                    className={`w-full rounded-lg border p-3 text-left ${TRANSITION_BTN} ${
                      isSelected
                        ? "border-[#ededed]/[0.16] bg-[#232325] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]"
                        : "border-[#ededed]/[0.08] bg-[#19191b] hover:border-[#ededed]/[0.14] hover:bg-[#1f1f22]"
                    }`}
                  >
                    <div className="mb-2 flex items-center justify-between gap-2 text-xs">
                      <span className={`inline-flex items-center gap-2 font-medium ${meta.text}`}>
                        <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
                        {meta.label}
                      </span>
                      <span className="font-mono text-xs text-[#85858b]">{f.env}</span>
                    </div>
                    <div className="text-[13px] font-medium leading-5 text-[#ededed]">{f.title}</div>
                    <div className="mt-1 text-xs leading-4 text-[#85858b]">{f.detail}</div>
                  </button>
                );
              })
            )}
          </div>
        </aside>

        <main className="min-h-[480px] min-w-0 flex-1 overflow-hidden bg-[#141415] lg:min-h-0">
          {tab === "graph" && (
            <GraphExplorer
              topology={topology}
              selectedNodeId={selectedNode?.id ?? null}
              onSelectNode={(id, label) => {
                setSelectedFindingId(null);
                void handleSelectNode(id, label);
              }}
            />
          )}
          {tab === "mermaid" && <MermaidView code={mermaidCode} env={env} />}
          {tab === "drift" && (
            <div className="flex h-full flex-col overflow-hidden bg-[#141415]">
              <div className="flex h-11 shrink-0 items-center justify-between border-b border-[#ededed]/[0.08] px-4">
                <div className="flex items-center gap-2 text-[13px] font-medium text-[#ededed]">
                  <GitCompare className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
                  <span>Environment drift</span>
                  <span className="font-mono text-xs font-normal text-[#85858b]">
                    staging → prod
                  </span>
                </div>
                <span className="font-mono text-xs tabular-nums text-[#85858b]">
                  {driftRows.length} differing keys
                </span>
              </div>

              <div className="flex-1 overflow-auto p-4">
                <div className="overflow-hidden rounded-xl border border-[#ededed]/[0.08] bg-[#19191b]">
                  <table className="w-full table-fixed border-collapse text-left text-xs">
                    <thead className="sticky top-0 bg-[#19191b]">
                      <tr className="border-b border-[#ededed]/[0.08] font-medium text-[#85858b]">
                        <th className="w-[16%] px-3 py-3 font-medium">Service</th>
                        <th className="w-[24%] px-3 py-3 font-medium">Key</th>
                        <th className="w-[20%] px-3 py-3 font-medium">staging</th>
                        <th className="w-[20%] px-3 py-3 font-medium">prod</th>
                        <th className="w-[20%] px-3 py-3 font-medium">prod source</th>
                      </tr>
                    </thead>
                    <tbody>
                      {driftRows.map((r) => (
                        <tr
                          key={`${r.service}-${r.key}`}
                          className="border-b border-[#ededed]/[0.06] transition-colors duration-150 ease-out last:border-b-0 hover:bg-[#232325]/60"
                        >
                          <td className="px-3 py-3 align-top font-medium text-[#ededed]">
                            {r.service}
                          </td>
                          <td className="break-all px-3 py-3 align-top font-mono text-[#a1a1a6]">
                            {r.key}
                          </td>
                          <td className="px-3 py-3 align-top font-mono tabular-nums">
                            <div className="break-all text-[#a1a1a6]">{r.value_a}</div>
                            <div className="mt-1 text-xs text-[#85858b]">{r.layer_a}</div>
                          </td>
                          <td className="px-3 py-3 align-top font-mono tabular-nums">
                            <div className="break-all text-[#d99b26]">{r.value_b}</div>
                            <div className="mt-1 text-xs text-[#85858b]">{r.layer_b}</div>
                          </td>
                          <td className="break-all px-3 py-3 align-top font-mono text-[#85858b]">
                            {r.source_b}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
          {tab === "cypher" && (
            <CypherDrawer
              executedCypher={executedCypher}
              sandboxFiles={sandboxData ? sandboxFiles : null}
            />
          )}
          {tab === "sandbox" && (
            <SandboxView
              files={sandboxFiles}
              activeEnv={env}
              isSandboxActive={Boolean(sandboxData)}
              running={sandboxRunning}
              error={sandboxError}
              findingsCount={findingsCount}
              onChangeFiles={setSandboxFiles}
              onAnalyze={(nextFiles) => handleAnalyzeSandbox(nextFiles)}
              onResetToStore={() => void handleResetToStore()}
              onOpenGraph={() => setTab("graph")}
            />
          )}
        </main>

        <aside className="w-full shrink-0 border-t border-[#ededed]/[0.08] bg-[#0f0f10] lg:w-[320px] lg:overflow-hidden lg:border-l lg:border-t-0">
          <ProvenanceDrawer
            env={env}
            selectedNode={selectedNode}
            selectedKey={selectedKey}
            configs={configs}
            provenance={provenance}
            blastRadius={blastRadius}
            findings={topology?.findings || []}
            onSelectKey={(k) =>
              selectedNode && void handleSelectKey(selectedNode.id, k, env)
            }
            onSelectNode={(id, label) => {
              setSelectedFindingId(null);
              void handleSelectNode(id, label);
            }}
          />
        </aside>
      </div>
    </div>
  );
}
