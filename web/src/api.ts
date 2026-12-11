export interface SummaryResponse {
  target: string;
  environments: string[];
  counts: {
    environments: number;
    services: number;
    config_keys: number;
    assignments: number;
    topics: number;
    tables: number;
    secrets: number;
    tf_resources: number;
  };
  findings_total: number;
  critical_total: number;
  high_total: number;
  medium_total: number;
  cypher: string;
}

export interface TopoNode {
  label: string;
  id: string;
  props: Record<string, unknown>;
}

export interface TopoEdge {
  source: string;
  source_label: string;
  rel_type: string;
  target: string;
  target_label: string;
  props: Record<string, unknown>;
}

export interface Finding {
  id: string;
  severity: "critical" | "high" | "medium";
  category: string;
  env: string;
  title: string;
  detail: string;
  entities: string[];
  source_file: string;
  cypher: string;
}

export interface TopologyResponse {
  env: string;
  nodes: TopoNode[];
  edges: TopoEdge[];
  findings: Finding[];
  flagged_entities: string[];
  cypher: Record<string, string>;
}

export interface ServiceConfigRow {
  key: string;
  effective_value: string;
  effective_layer: string;
  effective_source: string;
  effective_line: number;
  override_depth: number;
}

export interface ProvenanceRow {
  effective_value: string;
  rank_order: number;
  layer_rank: number;
  layer_name: string;
  value: string;
  declared_env: string;
  source_file: string;
  line: number;
  is_winner: boolean;
}

export interface BlastRow {
  kind: string;
  name: string;
  hops: number;
}

export interface DriftRow {
  service: string;
  key: string;
  value_a: string;
  layer_a: string;
  source_a: string;
  value_b: string;
  layer_b: string;
  source_b: string;
}

export interface CypherRunResponse {
  cypher: string;
  params: Record<string, unknown>;
  columns: string[];
  rows: Record<string, unknown>[];
}

export interface AnalyzeResponse {
  mode: "memory";
  active_env: string;
  summary: SummaryResponse;
  topology: TopologyResponse;
  mermaid: string;
  drift: DriftRow[];
  service_configs: Record<string, ServiceConfigRow[]>;
  provenance: Record<string, ProvenanceRow[]>;
  blast_radius: Record<string, BlastRow[]>;
}

const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, init);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  summary: () => fetchJson<SummaryResponse>("/api/summary"),
  topology: (env: string) =>
    fetchJson<TopologyResponse>(`/api/topology?env=${encodeURIComponent(env)}`),
  serviceConfigs: (service: string, env: string) =>
    fetchJson<{ cypher: string; rows: ServiceConfigRow[] }>(
      `/api/service/${encodeURIComponent(service)}/configs?env=${encodeURIComponent(env)}`
    ),
  provenance: (service: string, key: string, env: string) =>
    fetchJson<{ cypher: string; rows: ProvenanceRow[] }>(
      `/api/provenance?service=${encodeURIComponent(service)}&key=${encodeURIComponent(key)}&env=${encodeURIComponent(env)}`
    ),
  blastRadius: (target: string) =>
    fetchJson<{ cypher: string; rows: BlastRow[] }>(
      `/api/blast-radius?target=${encodeURIComponent(target)}`
    ),
  drift: (fromEnv: string, toEnv: string) =>
    fetchJson<{ cypher: string; rows: DriftRow[] }>(
      `/api/drift?from_env=${encodeURIComponent(fromEnv)}&to_env=${encodeURIComponent(toEnv)}`
    ),
  mermaid: (env: string) =>
    fetchJson<{ env: string; mermaid: string }>(
      `/api/mermaid?env=${encodeURIComponent(env)}`
    ),
  runCypher: (
    cypher: string,
    params: Record<string, unknown> = {},
    files?: Record<string, string>
  ) =>
    fetchJson<CypherRunResponse>("/api/cypher", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cypher, params, files: files || null }),
    }),
  analyze: (files: Record<string, string>, env: string) =>
    fetchJson<AnalyzeResponse>("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ files, env }),
    }),
};
