import { useState } from "react";
import { Play, Terminal } from "lucide-react";
import { CypherRunResponse, api } from "../api";

interface CypherDrawerProps {
  executedCypher: Record<string, string>;
  sandboxFiles?: Record<string, string> | null;
}

const TRANSITION_CTL =
  "transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#38bdf8]";

const PRESETS: { label: string; cypher: string }[] = [
  {
    label: "TLS & Timeout Mismatches",
    cypher:
      "MATCH (a:Service)-[c:CALLS {env:'prod'}]->(b:Service) WHERE c.tls_mismatch = true OR c.timeout_inversion = true RETURN a.name AS caller, b.name AS callee, c.url AS url, c.tls_mismatch AS tls_mismatch, c.timeout_inversion AS timeout_inversion",
  },
  {
    label: "order-service TLS Chain",
    cypher:
      "MATCH (k:ConfigKey {service:'order-service', env:'prod', key:'TLS_ENABLED'})-[:RESOLVED_FROM]->(w)-[:OVERRIDES*0..10]->(a) RETURN a.layer_name AS layer, a.value AS value, a.source_file AS source, a.line AS line ORDER BY a.rank_order",
  },
  {
    label: "Shared Secret Blast Radius",
    cypher:
      "MATCH (s:Service)-[m:MOUNTS_SECRET {env:'prod'}]->(sec:Secret) WITH sec, collect(DISTINCT s.name) AS services WHERE size(services) > 1 RETURN sec.name AS secret, services, size(services) AS blast_radius",
  },
  {
    label: "Dual-Writer Tables",
    cypher:
      "MATCH (s1:Service)-[w1:WRITES {env:'prod'}]->(t:Table)<-[w2:WRITES {env:'prod'}]-(s2:Service) WHERE s1.name < s2.name RETURN t.name AS table_name, s1.name AS writer_a, s2.name AS writer_b",
  },
];

export default function CypherDrawer({ executedCypher, sandboxFiles }: CypherDrawerProps) {
  const [queryText, setQueryText] = useState(PRESETS[0].cypher);
  const [result, setResult] = useState<CypherRunResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  const runQuery = async (cypherToRun: string = queryText) => {
    setRunning(true);
    setError(null);
    try {
      const res = await api.runCypher(cypherToRun, {}, sandboxFiles || undefined);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="flex h-full flex-col overflow-hidden bg-[#141415] text-xs">
      <div className="flex min-h-11 shrink-0 items-center justify-between gap-3 border-b border-[#ededed]/[0.08] px-4 py-2">
        <div className="flex items-center gap-2 text-[13px] font-medium text-[#ededed]">
          <Terminal className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
          <span>Cypher console</span>
        </div>
        <span className="font-mono text-xs text-[#85858b]">Read-only embedded store</span>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-hidden p-4">
        <div className="flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.label}
              onClick={() => {
                setQueryText(p.cypher);
                void runQuery(p.cypher);
              }}
              className={`h-8 rounded-lg border border-[#ededed]/[0.08] bg-[#19191b] px-3 text-xs text-[#a1a1a6] hover:border-[#ededed]/[0.16] hover:bg-[#232325] hover:text-[#ededed] ${TRANSITION_CTL}`}
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="flex items-start gap-3">
          <textarea
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            rows={4}
            spellCheck={false}
            aria-label="Cypher query input"
            className="flex-1 rounded-lg border border-[#ededed]/[0.1] bg-[#19191b] p-3 font-mono text-xs leading-5 text-[#ededed] transition-colors duration-150 ease-out focus-visible:border-[#38bdf8] focus-visible:outline-none"
          />
          <button
            onClick={() => void runQuery()}
            disabled={running}
            className={`inline-flex h-9 shrink-0 items-center gap-2 rounded-lg bg-[#ededed] px-4 text-xs font-medium text-[#141415] hover:bg-white disabled:opacity-50 ${TRANSITION_CTL}`}
          >
            <Play className="h-4 w-4 text-[#141415]" strokeWidth={1.5} />
            <span>{running ? "Running" : "Run Cypher"}</span>
          </button>
        </div>

        {error && (
          <div className="rounded-lg border border-[#e5484d]/30 bg-[#1d1516] p-3 text-xs text-[#ededed]">
            {error}
          </div>
        )}

        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-hidden">
          <div className="flex min-h-0 flex-[3] flex-col overflow-hidden rounded-xl border border-[#ededed]/[0.08] bg-[#19191b]">
            <div className="flex h-10 shrink-0 items-center justify-between border-b border-[#ededed]/[0.08] px-3 text-xs font-medium text-[#a1a1a6]">
              <span>Query results</span>
              <span className="font-mono tabular-nums text-[#85858b]">
                {result ? `${result.rows.length} rows` : "Idle"}
              </span>
            </div>
            <div className="min-h-0 flex-1 overflow-auto p-2">
              {result && result.rows.length > 0 ? (
                <table className="w-full border-collapse text-left font-mono text-xs tabular-nums">
                  <thead className="sticky top-0 bg-[#19191b]">
                    <tr className="border-b border-[#ededed]/[0.08] text-[#85858b]">
                      {result.columns.map((col) => (
                        <th key={col} className="px-2 py-2 font-medium">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.rows.map((row, i) => (
                      <tr
                        key={i}
                        className="border-b border-[#ededed]/[0.06] last:border-b-0 hover:bg-[#232325]/60"
                      >
                        {result.columns.map((col) => (
                          <td key={col} className="whitespace-nowrap px-2 py-2 text-[#ededed]">
                            {JSON.stringify(row[col])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div className="p-3 text-xs text-[#85858b]">
                  Run a query or choose a preset to inspect the graph
                </div>
              )}
            </div>
          </div>

          <div className="flex min-h-0 flex-[2] flex-col overflow-hidden rounded-xl border border-[#ededed]/[0.08] bg-[#19191b]">
            <div className="flex h-10 shrink-0 items-center justify-between border-b border-[#ededed]/[0.08] px-3 text-xs font-medium text-[#a1a1a6]">
              <span>Executed queries</span>
              <span className="font-mono tabular-nums text-[#85858b]">
                {Object.keys(executedCypher).length}
              </span>
            </div>
            <div className="grid min-h-0 flex-1 grid-cols-1 gap-2 overflow-auto p-2 md:grid-cols-2">
              {Object.entries(executedCypher).map(([name, cypher]) => (
                <div
                  key={name}
                  className="rounded-lg border border-[#ededed]/[0.06] bg-[#141415] p-3"
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-medium text-[#ededed]">{name}</span>
                    <button
                      onClick={() => {
                        setQueryText(cypher.trim());
                        void runQuery(cypher.trim());
                      }}
                      className={`rounded px-2 py-1 text-xs font-medium text-[#38bdf8] hover:bg-[#232325] ${TRANSITION_CTL}`}
                    >
                      Load &amp; run
                    </button>
                  </div>
                  <pre className="whitespace-pre-wrap font-mono text-xs leading-5 text-[#a1a1a6]">
                    {cypher.trim()}
                  </pre>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
