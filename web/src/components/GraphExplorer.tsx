import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { Core, ElementDefinition } from "cytoscape";
import { Maximize2, Network } from "lucide-react";
import { Finding, TopoEdge, TopoNode, TopologyResponse } from "../api";

interface GraphExplorerProps {
  topology: TopologyResponse | null;
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string, label: string) => void;
}

function edgeSeverity(edge: TopoEdge, findings: Finding[]): "critical" | "warn" | "ok" {
  const p = edge.props || {};
  if (edge.rel_type === "CALLS") {
    if (p.tls_mismatch || p.port_mismatch) return "critical";
    if (p.timeout_inversion) return "warn";
  }
  if (edge.rel_type === "SUBSCRIBES_TO" || edge.rel_type === "PUBLISHES_TO") {
    const broken = findings.some(
      (f) =>
        (f.category === "orphan_consumer" || f.category === "orphan_producer") &&
        f.entities.includes(edge.source) &&
        f.entities.includes(edge.target)
    );
    if (broken) return "critical";
  }
  if (edge.rel_type === "WRITES") {
    const dual = findings.some(
      (f) =>
        f.category === "dual_writer_table" &&
        f.entities.includes(edge.source) &&
        f.entities.includes(edge.target)
    );
    if (dual) return "warn";
  }
  if (edge.rel_type === "MOUNTS_SECRET") {
    const shared = findings.some(
      (f) => f.category === "shared_secret" && f.entities.includes(edge.target)
    );
    if (shared) return "warn";
  }
  return "ok";
}

function edgeLabelText(edge: TopoEdge, sev: "critical" | "warn" | "ok"): string {
  const p = edge.props || {};
  if (edge.rel_type === "CALLS" && (p.tls_mismatch || p.port_mismatch)) {
    return "CALLS [TLS MISMATCH]";
  }
  if (edge.rel_type === "CALLS" && p.timeout_inversion) {
    return "CALLS [TIMEOUT INV]";
  }
  if (sev === "critical" && edge.rel_type === "SUBSCRIBES_TO") {
    return "SUBSCRIBES [ORPHAN]";
  }
  if (sev === "warn" && edge.rel_type === "WRITES") {
    return "WRITES [DUAL]";
  }
  return edge.rel_type;
}

export default function GraphExplorer({
  topology,
  selectedNodeId,
  onSelectNode,
}: GraphExplorerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const [layoutMode, setLayoutMode] = useState<"breadthfirst" | "cose">("breadthfirst");
  const [showDepends, setShowDepends] = useState(false);

  const elements = useMemo<ElementDefinition[]>(() => {
    if (!topology) return [];
    const flagged = new Set(topology.flagged_entities);

    const visibleNodes = topology.nodes.filter((n: TopoNode) => {
      if (n.label === "TerraformResource") return false;
      if (!showDepends && n.label === "Service") {
        const k = String(n.props?.kind || "service");
        if (k === "datastore" || k === "broker") return false;
      }
      return true;
    });
    const nodeIds = new Set(visibleNodes.map((n) => n.id));

    const nodeEls: ElementDefinition[] = visibleNodes.map((n) => ({
      data: {
        id: n.id,
        label: n.id,
        kind: n.label,
        serviceKind: String(n.props?.kind || "service"),
        flagged: flagged.has(n.id) ? "yes" : "no",
      },
    }));

    const seenEdges = new Set<string>();
    const edgeEls: ElementDefinition[] = [];
    topology.edges.forEach((e, idx) => {
      if (!showDepends && (e.rel_type === "DEPENDS_ON" || e.rel_type === "CONFIGURES" || e.rel_type === "PROVISIONED_BY")) {
        return;
      }
      if (!nodeIds.has(e.source) || !nodeIds.has(e.target)) return;
      const sig = `${e.source}|${e.rel_type}|${e.target}`;
      if (seenEdges.has(sig)) return;
      seenEdges.add(sig);

      const sev = edgeSeverity(e, topology.findings);
      edgeEls.push({
        data: {
          id: `e_${idx}_${sig}`,
          source: e.source,
          target: e.target,
          relType: e.rel_type,
          severity: sev,
          label: edgeLabelText(e, sev),
        },
      });
    });

    return [...nodeEls, ...edgeEls];
  }, [topology, showDepends]);

  useEffect(() => {
    if (!containerRef.current) return;

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            color: "#e2e8f0",
            "font-size": "11px",
            "font-weight": 600,
            "text-valign": "bottom",
            "text-margin-y": 6,
            "background-color": "#1e293b",
            "border-width": 2,
            "border-color": "#38bdf8",
            width: 38,
            height: 38,
            shape: "round-rectangle",
          },
        },
        {
          selector: 'node[kind = "Topic"]',
          style: { shape: "hexagon", "border-color": "#22d3ee", "background-color": "#083344" },
        },
        {
          selector: 'node[kind = "Table"]',
          style: { shape: "barrel", "border-color": "#4ade80", "background-color": "#052e16" },
        },
        {
          selector: 'node[kind = "Secret"]',
          style: { shape: "diamond", "border-color": "#f59e0b", "background-color": "#451a03" },
        },
        {
          selector: 'node[flagged = "yes"]',
          style: {
            "border-color": "#ef4444",
            "border-width": 3,
            "background-color": "#450a0a",
          },
        },
        {
          selector: "node:selected",
          style: {
            "border-color": "#ffffff",
            "border-width": 3,
          },
        },
        {
          selector: "edge",
          style: {
            width: 2,
            "line-color": "#475569",
            "target-arrow-color": "#475569",
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
            label: "data(label)",
            "font-size": "9px",
            color: "#94a3b8",
            "text-background-color": "#020617",
            "text-background-opacity": 0.85,
            "text-background-padding": "2px",
          },
        },
        {
          selector: 'edge[relType = "CALLS"]',
          style: { "line-color": "#38bdf8", "target-arrow-color": "#38bdf8" },
        },
        {
          selector: 'edge[relType = "PUBLISHES_TO"], edge[relType = "SUBSCRIBES_TO"]',
          style: { "line-color": "#22d3ee", "target-arrow-color": "#22d3ee" },
        },
        {
          selector: 'edge[relType = "READS"], edge[relType = "DEPENDS_ON"], edge[relType = "MOUNTS_SECRET"]',
          style: { "line-style": "dashed" },
        },
        {
          selector: 'edge[severity = "warn"]',
          style: {
            width: 3,
            "line-color": "#f59e0b",
            "target-arrow-color": "#f59e0b",
            color: "#fbbf24",
          },
        },
        {
          selector: 'edge[severity = "critical"]',
          style: {
            width: 3.5,
            "line-color": "#ef4444",
            "target-arrow-color": "#ef4444",
            color: "#fca5a5",
            "font-weight": 700,
          },
        },
      ],
      layout:
        layoutMode === "breadthfirst"
          ? { name: "breadthfirst", directed: true, spacingFactor: 1.9, padding: 36, avoidOverlap: true }
          : { name: "cose", animate: false, nodeRepulsion: () => 28000, idealEdgeLength: () => 170, padding: 36 },
    });

    cy.on("tap", "node", (evt) => {
      const data = evt.target.data();
      onSelectNode(data.id, data.kind);
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [elements, layoutMode, onSelectNode]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || !selectedNodeId) return;
    cy.nodes().unselect();
    const target = cy.getElementById(selectedNodeId);
    if (target && target.length > 0) {
      target.select();
    }
  }, [selectedNodeId]);

  return (
    <div className="relative flex h-full flex-col bg-slate-950">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-3 py-2 text-xs">
        <div className="flex items-center gap-3 text-slate-300">
          <span className="flex items-center gap-1.5 font-medium text-sky-400">
            <Network className="h-3.5 w-3.5" /> Interactive Topology
          </span>
          <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-red-500" /> Misconverged</span>
          <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-amber-500" /> Coupling / Warning</span>
          <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-cyan-400" /> Topic</span>
          <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-green-400" /> Table</span>
        </div>
        <div className="flex items-center gap-2">
          <label className="flex cursor-pointer items-center gap-1.5 text-slate-400">
            <input
              type="checkbox"
              checked={showDepends}
              onChange={(e) => setShowDepends(e.target.checked)}
              className="rounded border-slate-700 bg-slate-900"
            />
            Show Infra / depends_on
          </label>
          <button
            onClick={() => setLayoutMode((m) => (m === "breadthfirst" ? "cose" : "breadthfirst"))}
            className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200 hover:bg-slate-800"
          >
            Layout: {layoutMode === "breadthfirst" ? "Flow" : "Force"}
          </button>
          <button
            onClick={() => cyRef.current?.fit(undefined, 28)}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200 hover:bg-slate-800"
          >
            <Maximize2 className="h-3 w-3" /> Fit
          </button>
        </div>
      </div>
      <div ref={containerRef} className="flex-1" />
    </div>
  );
}
