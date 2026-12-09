import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, GitCompare, Network, ShieldCheck, Terminal, Workflow } from "lucide-react";
import {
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

type Tab = "graph" | "mermaid" | "drift" | "cypher";

export default function App() {
  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [env, setEnv] = useState("prod");
  const [tab, setTab] = useState<Tab>("graph");
  const [topology, setTopology] = useState<TopologyResponse | null>(null);
  const [mermaidCode, setMermaidCode] = useState("");
  const [driftRows, setDriftRows] = useState<DriftRow[]>([]);

  const [selectedNode, setSelectedNode] = useState<{ id: string; label: string } | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [configs, setConfigs] = useState<ServiceConfigRow[]>([]);
  const [provenance, setProvenance] = useState<ProvenanceRow[]>([]);
  const [blastRadius, setBlastRadius] = useState<BlastRow[]>([]);
  const [executedCypher, setExecutedCypher] = useState<Record<string, string>>({});

  useEffect(() => {
    api.summary().then((s) => {
      setSummary(s);
      if (s.environments.length > 0 && !s.environments.includes(env)) {
        setEnv(s.environments[0]);
      }
    });
    api.drift("staging", "prod").then((d) => setDriftRows(d.rows)).catch(() => {});
  }, []);

  useEffect(() => {
    api.topology(env).then((t) => {
      setTopology(t);
      setExecutedCypher(t.cypher || {});
    });
    api.mermaid(env).then((m) => setMermaidCode(m.mermaid));
  }, [env]);

  const handleSelectKey = useCallback(
    async (service: string, key: string, targetEnv: string) => {
      const activeEnv = targetEnv === "all" ? "prod" : targetEnv;
      setSelectedKey(key);
      const res = await api.provenance(service, key, activeEnv);
      setProvenance(res.rows);
      setExecutedCypher((prev) => ({ ...prev, provenance: res.cypher }));
    },
    []
  );

  const handleSelectNode = useCallback(
    async (nodeId: string, label: string, preferredKey?: string) => {
      const activeEnv = env === "all" ? "prod" : env;
      setSelectedNode({ id: nodeId, label });
      setProvenance([]);
      setSelectedKey(null);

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
    [env, handleSelectKey]
  );

  const handleSelectFinding = async (f: Finding) => {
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

  const sevBadge = (sev: string) => {
    if (sev === "critical") return "bg-red-500/20 text-red-300 border-red-700/60";
    if (sev === "high") return "bg-amber-500/20 text-amber-300 border-amber-700/60";
    return "bg-purple-500/20 text-purple-300 border-purple-700/60";
  };

  return (
    <div className="flex h-screen flex-col bg-slate-950 text-slate-100">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 font-bold tracking-tight text-white">
            <ShieldCheck className="h-5 w-5 text-cyan-400" />
            <span>DriftGraph</span>
          </div>
          <span className="rounded border border-slate-700 bg-slate-950 px-2 py-0.5 text-[11px] text-slate-400">
            Powered by Relate Cypher
          </span>
          {summary && (
            <div className="hidden items-center gap-2 text-xs text-slate-300 md:flex">
              <span className="rounded bg-slate-800 px-2 py-0.5">{summary.counts.services} services</span>
              <span className="rounded bg-slate-800 px-2 py-0.5">{summary.counts.config_keys} keys</span>
              <span className="rounded bg-slate-800 px-2 py-0.5">{summary.counts.assignments} assignments</span>
              <span className="rounded bg-red-950 px-2 py-0.5 text-red-300">
                {topology?.findings.length ?? summary.findings_total} findings
              </span>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2 text-xs">
          <label className="text-slate-400">Env:</label>
          <select
            value={env}
            onChange={(e) => setEnv(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
          >
            {(summary?.environments || ["prod", "staging"]).map((e) => (
              <option key={e} value={e}>
                {e}
              </option>
            ))}
            <option value="all">all</option>
          </select>

          <nav className="ml-2 flex rounded border border-slate-800 bg-slate-950 p-0.5">
            {[
              { id: "graph" as Tab, label: "Graph", icon: Network },
              { id: "mermaid" as Tab, label: "Mermaid", icon: Workflow },
              { id: "drift" as Tab, label: "Env Drift", icon: GitCompare },
              { id: "cypher" as Tab, label: "Cypher", icon: Terminal },
            ].map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition ${
                  tab === id
                    ? "bg-cyan-600 text-white"
                    : "text-slate-400 hover:text-slate-100"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <div className="flex flex-1 overflow-hidden">
        <aside className="w-80 shrink-0 overflow-y-auto border-r border-slate-800 bg-slate-900/40 p-3">
          <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-300">
            <span className="flex items-center gap-1.5">
              <AlertTriangle className="h-3.5 w-3.5 text-red-400" />
              Misconvergence Findings ({topology?.findings.length ?? 0})
            </span>
          </div>
          <div className="space-y-2">
            {(topology?.findings || []).map((f) => (
              <button
                key={f.id}
                onClick={() => void handleSelectFinding(f)}
                className="w-full rounded-lg border border-slate-800 bg-slate-950/80 p-2.5 text-left text-xs transition hover:border-red-700/70"
              >
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold uppercase ${sevBadge(f.severity)}`}>
                    {f.severity}
                  </span>
                  <span className="text-[10px] text-slate-500">{f.env}</span>
                </div>
                <div className="font-semibold text-slate-100">{f.title}</div>
                <div className="mt-1 text-[11px] leading-relaxed text-slate-400">{f.detail}</div>
              </button>
            ))}
          </div>
        </aside>

        <main className="flex-1 overflow-hidden">
          {tab === "graph" && (
            <GraphExplorer
              topology={topology}
              selectedNodeId={selectedNode?.id ?? null}
              onSelectNode={(id, label) => void handleSelectNode(id, label)}
            />
          )}
          {tab === "mermaid" && <MermaidView code={mermaidCode} env={env} />}
          {tab === "drift" && (
            <div className="h-full overflow-auto p-4 text-xs">
              <h2 className="mb-3 text-sm font-semibold text-slate-200">
                Environment Drift: staging vs prod ({driftRows.length} differing keys)
              </h2>
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="px-3 py-2">Service</th>
                    <th className="px-3 py-2">Key</th>
                    <th className="px-3 py-2">staging</th>
                    <th className="px-3 py-2">prod</th>
                    <th className="px-3 py-2">prod source</th>
                  </tr>
                </thead>
                <tbody>
                  {driftRows.map((r) => (
                    <tr key={`${r.service}-${r.key}`} className="border-b border-slate-800/60">
                      <td className="px-3 py-2 font-semibold text-cyan-300">{r.service}</td>
                      <td className="px-3 py-2 font-mono">{r.key}</td>
                      <td className="px-3 py-2 font-mono text-slate-300">
                        {r.value_a} <span className="text-slate-500">({r.layer_a})</span>
                      </td>
                      <td className="px-3 py-2 font-mono text-amber-300">
                        {r.value_b} <span className="text-slate-500">({r.layer_b})</span>
                      </td>
                      <td className="px-3 py-2 text-slate-400">{r.source_b}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {tab === "cypher" && <CypherDrawer executedCypher={executedCypher} />}
        </main>

        <aside className="w-96 shrink-0 border-l border-slate-800">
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
            onSelectNode={(id, label) => void handleSelectNode(id, label)}
          />
        </aside>
      </div>
    </div>
  );
}
