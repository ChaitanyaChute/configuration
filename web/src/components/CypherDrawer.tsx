import { useState } from "react";
import { Play, Terminal } from "lucide-react";
import { CypherRunResponse, api } from "../api";

interface CypherDrawerProps {
  executedCypher: Record<string, string>;
}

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

export default function CypherDrawer({ executedCypher }: CypherDrawerProps) {
  const [queryText, setQueryText] = useState(PRESETS[0].cypher);
  const [result, setResult] = useState<CypherRunResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  const runQuery = async (cypherToRun: string = queryText) => {
    setRunning(true);
    setError(null);
    try {
      const res = await api.runCypher(cypherToRun);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="flex h-full flex-col overflow-hidden bg-slate-950 p-4 text-xs">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold text-cyan-300">
          <Terminal className="h-4 w-4" /> Relate Cypher Explorer (Live Embedded Store)
        </div>
        <div className="flex flex-wrap gap-1.5">
          {PRESETS.map((p) => (
            <button
              key={p.label}
              onClick={() => {
                setQueryText(p.cypher);
                void runQuery(p.cypher);
              }}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-200 hover:border-cyan-500"
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>

      <div className="mb-3 flex gap-2">
        <textarea
          value={queryText}
          onChange={(e) => setQueryText(e.target.value)}
          rows={3}
          className="flex-1 rounded border border-slate-700 bg-slate-900 p-2.5 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
        />
        <button
          onClick={() => void runQuery()}
          disabled={running}
          className="inline-flex items-center gap-1.5 self-start rounded bg-cyan-600 px-3 py-2 font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" /> {running ? "Running..." : "Run Cypher"}
        </button>
      </div>

      {error && (
        <div className="mb-3 rounded border border-red-800 bg-red-950/60 p-2.5 text-red-200">
          {error}
        </div>
      )}

      <div className="grid flex-1 grid-cols-1 gap-4 overflow-hidden lg:grid-cols-2">
        <div className="flex flex-col overflow-hidden rounded border border-slate-800 bg-slate-900/50">
          <div className="border-b border-slate-800 px-3 py-2 font-semibold text-slate-300">
            Query Results {result ? `(${result.rows.length} rows)` : ""}
          </div>
          <div className="flex-1 overflow-auto p-2">
            {result && result.rows.length > 0 ? (
              <table className="w-full border-collapse text-left font-mono text-[11px]">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    {result.columns.map((col) => (
                      <th key={col} className="px-2 py-1.5">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.rows.map((row, i) => (
                    <tr key={i} className="border-b border-slate-800/60">
                      {result.columns.map((col) => (
                        <td key={col} className="px-2 py-1.5 text-slate-200">
                          {JSON.stringify(row[col])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="p-3 text-slate-500">
                Click &ldquo;Run Cypher&rdquo; or pick a preset above to execute live against Relate.
              </div>
            )}
          </div>
        </div>

        <div className="flex flex-col overflow-hidden rounded border border-slate-800 bg-slate-900/50">
          <div className="border-b border-slate-800 px-3 py-2 font-semibold text-slate-300">
            Queries Executed by DriftGraph Views
          </div>
          <div className="flex-1 space-y-2 overflow-auto p-2.5">
            {Object.entries(executedCypher).map(([name, cypher]) => (
              <div key={name} className="rounded border border-slate-800 bg-slate-950 p-2">
                <div className="mb-1 flex items-center justify-between">
                  <span className="font-semibold text-cyan-400">{name}</span>
                  <button
                    onClick={() => {
                      setQueryText(cypher.trim());
                      void runQuery(cypher.trim());
                    }}
                    className="text-[10px] text-slate-400 hover:text-white"
                  >
                    Load & Run
                  </button>
                </div>
                <pre className="whitespace-pre-wrap font-mono text-[11px] text-slate-300">
                  {cypher.trim()}
                </pre>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
