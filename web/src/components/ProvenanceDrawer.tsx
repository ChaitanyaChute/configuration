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

const TRANSITION_ROW =
  "transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#38bdf8]";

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
      <div className="flex h-full flex-col items-center justify-center p-6 text-center">
        <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-lg border border-[#ededed]/[0.08] bg-[#19191b]">
          <Layers className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
        </div>
        <p className="text-[13px] font-medium text-[#ededed]">Select a node or finding</p>
        <p className="mt-1 max-w-[240px] text-xs leading-5 text-[#85858b]">
          Inspect <code className="font-mono text-[#a1a1a6]">OVERRIDES</code> provenance and 1–2 hop blast radius
        </p>
      </div>
    );
  }

  const nodeFindings = findings.filter((f) => f.entities.includes(selectedNode.id));

  return (
    <div className="flex h-full flex-col overflow-y-auto bg-[#0f0f10] p-4 text-xs">
      <div className="mb-4 flex items-start justify-between gap-3 border-b border-[#ededed]/[0.08] pb-3">
        <div className="min-w-0">
          <div className="text-xs text-[#85858b]">{selectedNode.label}</div>
          <h2 className="mt-1 truncate text-base font-medium text-[#ededed]">
            {selectedNode.id}
          </h2>
        </div>
        <span className="shrink-0 rounded border border-[#ededed]/[0.08] bg-[#19191b] px-2 py-1 font-mono text-xs text-[#a1a1a6]">
          env: {env}
        </span>
      </div>

      {nodeFindings.length > 0 && (
        <div className="mb-4 space-y-2">
          <div className="flex items-center justify-between text-xs font-medium text-[#e5484d]">
            <span className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4" strokeWidth={1.5} />
              <span>Active findings</span>
            </span>
            <span className="font-mono tabular-nums text-[#85858b]">{nodeFindings.length}</span>
          </div>
          {nodeFindings.map((f) => (
            <div
              key={f.id}
              className="rounded-lg border border-[#e5484d]/25 bg-[#1d1516] p-3"
            >
              <div className="text-[13px] font-medium leading-5 text-[#ededed]">{f.title}</div>
              <div className="mt-1 text-xs leading-4 text-[#a1a1a6]">{f.detail}</div>
            </div>
          ))}
        </div>
      )}

      {selectedKey && provenance.length > 0 && (
        <div className="mb-4 rounded-xl border border-[#ededed]/[0.08] bg-[#19191b] p-3">
          <div className="mb-3 flex items-center justify-between gap-2">
            <span className="truncate text-xs font-medium text-[#ededed]">
              Overrides · <code className="font-mono text-[#38bdf8]">{selectedKey}</code>
            </span>
            <span className="shrink-0 font-mono text-xs tabular-nums text-[#85858b]">
              {provenance.length} layers
            </span>
          </div>

          <div className="relative space-y-2 pl-5 before:absolute before:bottom-3 before:left-[6px] before:top-3 before:w-px before:bg-[#ededed]/[0.1]">
            {provenance.map((row, idx) => (
              <div
                key={`${row.source_file}-${row.line}-${idx}`}
                className={`relative rounded-lg border p-3 ${
                  row.is_winner
                    ? "border-[#4cc38a]/30 bg-[#151e19]"
                    : "border-[#ededed]/[0.06] bg-[#141415]"
                }`}
              >
                <span
                  aria-hidden="true"
                  className={`absolute -left-[18px] top-4 h-2 w-2 rounded-full border ${
                    row.is_winner
                      ? "border-[#4cc38a] bg-[#4cc38a]"
                      : "border-[#85858b] bg-[#19191b]"
                  }`}
                />
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span
                    className={`font-medium ${
                      row.is_winner ? "text-[#4cc38a]" : "text-[#85858b]"
                    }`}
                  >
                    {row.is_winner ? "Active" : "Overridden"}
                  </span>
                  <span className="font-mono tabular-nums text-[#85858b]">
                    {row.layer_name} · r{row.layer_rank}
                  </span>
                </div>
                <div className="mt-1 break-all font-mono text-[13px] font-medium text-[#ededed]">
                  {row.value}
                </div>
                <div className="mt-2 flex items-center gap-2 font-mono text-xs tabular-nums text-[#85858b]">
                  <FileCode2 className="h-4 w-4 shrink-0" strokeWidth={1.5} />
                  <span className="truncate">
                    {row.source_file}:{row.line}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {configs.length > 0 && (
        <div className="mb-4">
          <div className="mb-2 flex items-center justify-between text-xs font-medium text-[#a1a1a6]">
            <span>Config keys</span>
            <span className="font-mono tabular-nums text-[#85858b]">{configs.length}</span>
          </div>
          <div className="space-y-2">
            {configs.map((cfg) => {
              const isSelected = selectedKey === cfg.key;
              return (
                <button
                  key={cfg.key}
                  onClick={() => onSelectKey(cfg.key)}
                  className={`flex w-full flex-col gap-1 rounded-lg border px-3 py-2 text-left ${TRANSITION_ROW} ${
                    isSelected
                      ? "border-[#38bdf8]/40 bg-[#232325] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]"
                      : "border-[#ededed]/[0.08] bg-[#19191b] hover:border-[#ededed]/[0.14] hover:bg-[#1f1f22]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-xs font-medium text-[#ededed]">
                      {cfg.key}
                    </span>
                    {cfg.override_depth > 1 && (
                      <span className="shrink-0 font-mono text-xs tabular-nums text-[#d99b26]">
                        {cfg.override_depth} layers
                      </span>
                    )}
                  </div>
                  <div
                    className={`break-all font-mono text-xs tabular-nums ${
                      isSelected ? "text-[#38bdf8]" : "text-[#a1a1a6]"
                    }`}
                  >
                    {cfg.effective_value}
                  </div>
                  <div className="truncate font-mono text-xs tabular-nums text-[#85858b]">
                    {cfg.effective_source}:{cfg.effective_line}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {blastRadius.length > 0 && (
        <div>
          <div className="mb-2 flex items-center justify-between text-xs font-medium text-[#a1a1a6]">
            <span className="flex items-center gap-2">
              <Flame className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
              <span>Blast radius</span>
            </span>
            <span className="font-mono text-[#85858b]">1–2 hops</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {blastRadius.map((b) => (
              <button
                key={`${b.kind}-${b.name}`}
                onClick={() => onSelectNode(b.name, b.kind)}
                className={`rounded-lg border border-[#ededed]/[0.08] bg-[#19191b] px-3 py-2 text-left text-xs hover:border-[#ededed]/[0.18] hover:bg-[#232325] ${TRANSITION_ROW}`}
              >
                <span className="font-mono tabular-nums text-[#85858b]">
                  {b.hops} hop · {b.kind}{" "}
                </span>
                <span className="font-medium text-[#ededed]">{b.name}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
