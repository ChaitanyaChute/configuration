import { FileCode2, Flame, Layers, ShieldAlert } from "lucide-react";
import { BlastRow, Finding, ProvenanceRow, ServiceConfigRow } from "../api";

interface ProvenanceDrawerProps {
  env: string;
  selectedNode: { id: string; label: string } | null;
  selectedKey: string | null;
  configs: ServiceConfigRow[];
  provenance: ProvenanceRow[];
  blastRadius: BlastRow[];
  findings: Finding[];
  onSelectKey: (key: string) => void;
  onSelectNode: (id: string, label: string) => void;
}

export default function ProvenanceDrawer({
  env,
  selectedNode,
  selectedKey,
  configs,
  provenance,
  blastRadius,
  findings,
  onSelectKey,
  onSelectNode,
}: ProvenanceDrawerProps) {
  if (!selectedNode) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-6 text-center text-xs text-slate-400">
        <Layers className="mb-2 h-8 w-8 text-slate-600" />
        <p className="font-medium text-slate-300">Click any node or finding</p>
        <p className="mt-1">
          Inspect exact config override provenance (<code className="text-sky-400">OVERRIDES</code> chains) and 1–2 hop blast radius.
        </p>
      </div>
    );
  }

  const nodeFindings = findings.filter((f) => f.entities.includes(selectedNode.id));

  return (
    <div className="flex h-full flex-col overflow-y-auto bg-slate-900/60 p-4 text-xs">
      <div className="mb-3 flex items-center justify-between border-b border-slate-800 pb-2">
        <div>
          <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-sky-400">
            {selectedNode.label}
          </span>
          <h2 className="mt-1 text-base font-semibold text-white">{selectedNode.id}</h2>
        </div>
        <span className="rounded border border-slate-700 px-2 py-0.5 text-[11px] text-slate-300">
          env: {env}
        </span>
      </div>

      {nodeFindings.length > 0 && (
        <div className="mb-4 space-y-2">
          <div className="flex items-center gap-1.5 font-semibold text-red-400">
            <ShieldAlert className="h-3.5 w-3.5" /> Active Findings ({nodeFindings.length})
          </div>
          {nodeFindings.map((f) => (
            <div key={f.id} className="rounded border border-red-900/70 bg-red-950/40 p-2.5">
              <div className="font-semibold text-red-200">{f.title}</div>
              <div className="mt-0.5 text-red-300/80">{f.detail}</div>
            </div>
          ))}
        </div>
      )}

      {selectedKey && provenance.length > 0 && (
        <div className="mb-4 rounded-lg border border-sky-900/60 bg-slate-950/90 p-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold text-sky-300">
              OVERRIDES Chain: <code className="text-white">{selectedKey}</code>
            </span>
            <span className="text-[10px] text-slate-400">{provenance.length} layers</span>
          </div>
          <div className="space-y-2">
            {provenance.map((row, idx) => (
              <div
                key={`${row.source_file}-${row.line}-${idx}`}
                className={`rounded border p-2 ${
                  row.is_winner
                    ? "border-emerald-600/60 bg-emerald-950/30"
                    : "border-slate-800 bg-slate-900/70 opacity-75"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                      row.is_winner
                        ? "bg-emerald-500/20 text-emerald-300"
                        : "bg-slate-800 text-slate-400"
                    }`}
                  >
                    {row.is_winner ? "ACTIVE" : "OVERRIDDEN"}
                  </span>
                  <span className="text-[11px] text-slate-400">
                    {row.layer_name} (rank {row.layer_rank})
                  </span>
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-white">
                  {row.value}
                </div>
                <div className="mt-1 flex items-center gap-1 text-[11px] text-slate-400">
                  <FileCode2 className="h-3 w-3" />
                  {row.source_file}:{row.line}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {configs.length > 0 && (
        <div className="mb-4">
          <div className="mb-1.5 font-semibold text-slate-300">
            Resolved Config Keys ({configs.length}) — click to trace
          </div>
          <div className="space-y-1">
            {configs.map((cfg) => (
              <button
                key={cfg.key}
                onClick={() => onSelectKey(cfg.key)}
                className={`flex w-full items-center justify-between rounded border px-2.5 py-1.5 text-left transition ${
                  selectedKey === cfg.key
                    ? "border-sky-500 bg-sky-950/40"
                    : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                }`}
              >
                <div className="min-w-0 pr-2">
                  <div className="truncate font-mono font-medium text-slate-200">{cfg.key}</div>
                  <div className="truncate text-[10px] text-slate-400">
                    {cfg.effective_source}:{cfg.effective_line}
                  </div>
                </div>
                <div className="text-right">
                  <div className="font-mono text-sky-300">{cfg.effective_value}</div>
                  {cfg.override_depth > 1 && (
                    <div className="text-[10px] text-amber-400">
                      {cfg.override_depth} layers
                    </div>
                  )}
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {blastRadius.length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-amber-300">
            <Flame className="h-3.5 w-3.5" /> Blast Radius (1–2 Hops)
          </div>
          <div className="flex flex-wrap gap-1.5">
            {blastRadius.map((b) => (
              <button
                key={`${b.kind}-${b.name}`}
                onClick={() => onSelectNode(b.name, b.kind)}
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] hover:border-sky-500"
              >
                <span className="text-slate-400">{b.hops}h {b.kind}:</span>{" "}
                <span className="font-medium text-slate-100">{b.name}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
