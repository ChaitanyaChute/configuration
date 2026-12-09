import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { Core, ElementDefinition } from "cytoscape";
import { Maximize2, Network } from "lucide-react";
import { Finding, TopoEdge, TopoNode, TopologyResponse } from "../api";

interface GraphExplorerProps {
  topology: TopologyResponse | null;
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string, label: string) => void;
}

const TRANSITION_CTL =
  "transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#38bdf8]";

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
    return "CALLS · TLS mismatch";
  }
  if (edge.rel_type === "CALLS" && p.timeout_inversion) {
    return "CALLS · Timeout inv";
  }
  if (sev === "critical" && edge.rel_type === "SUBSCRIBES_TO") {
    return "SUBSCRIBES · Orphan";
  }
  if (sev === "warn" && edge.rel_type === "WRITES") {
    return "WRITES · Dual";
  }
  return edge.rel_type;
}

interface PositionedNode {
  id: string;
  kind: string;
  serviceKind: string;
}

/**
 * Compute deterministic left-to-right architectural lanes so labels and nodes
 * never pack onto a single colliding breadthfirst row.
 */
function computeFlowPositions(
  nodes: PositionedNode[],
  edges: { source: string; target: string; relType: string }[]
): Record<string, { x: number; y: number }> {
  const incomingCalls = new Set<string>();
  const outgoingCalls = new Set<string>();
  const neighbors = new Map<string, Set<string>>();

  for (const n of nodes) neighbors.set(n.id, new Set());

  for (const e of edges) {
    neighbors.get(e.source)?.add(e.target);
    neighbors.get(e.target)?.add(e.source);
    if (e.relType === "CALLS") {
      outgoingCalls.add(e.source);
      incomingCalls.add(e.target);
    }
  }

  const col0: PositionedNode[] = [];
  const col1: PositionedNode[] = [];
  const col2: PositionedNode[] = [];
  const col3: PositionedNode[] = [];

  for (const n of nodes) {
    if (n.kind === "Service") {
      if (n.serviceKind === "datastore" || n.serviceKind === "broker") {
        col3.push(n);
      } else if (outgoingCalls.has(n.id) && !incomingCalls.has(n.id)) {
        col0.push(n);
      } else {
        col1.push(n);
      }
    } else if (n.kind === "Topic" || n.kind === "Table") {
      col2.push(n);
    } else {
      col3.push(n);
    }
  }

  col0.sort((a, b) => a.id.localeCompare(b.id));
  col1.sort((a, b) => {
    const aCalled = incomingCalls.has(a.id) ? 0 : 1;
    const bCalled = incomingCalls.has(b.id) ? 0 : 1;
    return aCalled - bCalled || a.id.localeCompare(b.id);
  });

  const positions: Record<string, { x: number; y: number }> = {};
  const rowGap = 112;
  const colX = [0, 280, 620, 920];

  const placeColumn = (items: PositionedNode[], x: number) => {
    const startY = -((items.length - 1) * rowGap) / 2;
    items.forEach((item, idx) => {
      positions[item.id] = { x, y: startY + idx * rowGap };
    });
  };

  placeColumn(col0, colX[0]);
  placeColumn(col1, colX[1]);

  const avgNeighborY = (id: string) => {
    const linked = Array.from(neighbors.get(id) ?? []);
    const ys = linked
      .map((nbr) => positions[nbr]?.y)
      .filter((y): y is number => typeof y === "number");
    if (ys.length === 0) return 0;
    return ys.reduce((acc, v) => acc + v, 0) / ys.length;
  };

  col2.sort((a, b) => avgNeighborY(a.id) - avgNeighborY(b.id) || a.id.localeCompare(b.id));
  placeColumn(col2, colX[2]);

  col3.sort((a, b) => avgNeighborY(a.id) - avgNeighborY(b.id) || a.id.localeCompare(b.id));
  placeColumn(col3, colX[3]);

  return positions;
}

export default function GraphExplorer({
  topology,
  selectedNodeId,
  onSelectNode,
}: GraphExplorerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const [layoutMode, setLayoutMode] = useState<"flow" | "cose">("flow");
  const [showDepends, setShowDepends] = useState(false);

  const { elements, flowPositions } = useMemo(() => {
    if (!topology) {
      return { elements: [] as ElementDefinition[], flowPositions: {} as Record<string, { x: number; y: number }> };
    }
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

    const nodeInputs: PositionedNode[] = visibleNodes.map((n) => ({
      id: n.id,
      kind: n.label,
      serviceKind: String(n.props?.kind || "service"),
    }));

    const nodeEls: ElementDefinition[] = nodeInputs.map((n) => ({
      data: {
        id: n.id,
        label: n.id,
        kind: n.kind,
        serviceKind: n.serviceKind,
        flagged: flagged.has(n.id) ? "yes" : "no",
      },
    }));

    const seenEdges = new Set<string>();
    const edgeInputs: { source: string; target: string; relType: string }[] = [];
    const edgeEls: ElementDefinition[] = [];
    topology.edges.forEach((e, idx) => {
      if (
        !showDepends &&
        (e.rel_type === "DEPENDS_ON" || e.rel_type === "CONFIGURES" || e.rel_type === "PROVISIONED_BY")
      ) {
        return;
      }
      if (!nodeIds.has(e.source) || !nodeIds.has(e.target)) return;
      const sig = `${e.source}|${e.rel_type}|${e.target}`;
      if (seenEdges.has(sig)) return;
      seenEdges.add(sig);

      const sev = edgeSeverity(e, topology.findings);
      edgeInputs.push({ source: e.source, target: e.target, relType: e.rel_type });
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

    return {
      elements: [...nodeEls, ...edgeEls],
      flowPositions: computeFlowPositions(nodeInputs, edgeInputs),
    };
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
            color: "#ededed",
            "font-family": '"IBM Plex Mono", ui-monospace, monospace',
            "font-size": "11px",
            "font-weight": 500,
            "text-valign": "bottom",
            "text-margin-y": 8,
            "text-background-color": "#141415",
            "text-background-opacity": 0.9,
            "text-background-padding": "2px",
            "background-color": "#19191b",
            "border-width": 1.5,
            "border-color": "#38bdf8",
            width: 36,
            height: 36,
            shape: "round-rectangle",
          },
        },
        {
          selector: 'node[kind = "Topic"]',
          style: { shape: "hexagon", "border-color": "#38bdf8", "background-color": "#19191b" },
        },
        {
          selector: 'node[kind = "Table"]',
          style: { shape: "barrel", "border-color": "#4cc38a", "background-color": "#19191b" },
        },
        {
          selector: 'node[kind = "Secret"]',
          style: { shape: "diamond", "border-color": "#d99b26", "background-color": "#19191b" },
        },
        {
          selector: 'node[serviceKind = "datastore"], node[serviceKind = "broker"]',
          style: { shape: "barrel", "border-color": "#85858b", "background-color": "#19191b" },
        },
        {
          selector: 'node[flagged = "yes"]',
          style: {
            "border-color": "#e5484d",
            "border-width": 2,
            "background-color": "#241718",
          },
        },
        {
          selector: "node:selected",
          style: {
            "border-color": "#ededed",
            "border-width": 2.5,
            "background-color": "#232325",
          },
        },
        {
          selector: "edge",
          style: {
            width: 1.5,
            "line-color": "#3f3f46",
            "target-arrow-color": "#52525b",
            "target-arrow-shape": "triangle",
            "arrow-scale": 0.85,
            "curve-style": "bezier",
            "control-point-step-size": 44,
            label: "",
            "font-family": '"IBM Plex Mono", ui-monospace, monospace',
            "font-size": "10px",
            "font-weight": 400,
            color: "#85858b",
            "text-background-color": "#141415",
            "text-background-opacity": 0.92,
            "text-background-padding": "3px",
          },
        },
        {
          selector: 'edge[relType = "CALLS"], edge.focused',
          style: {
            label: "data(label)",
            color: "#a1a1a6",
          },
        },
        {
          selector: 'edge[relType = "CALLS"]',
          style: { "line-color": "#38bdf8", "target-arrow-color": "#38bdf8" },
        },
        {
          selector: 'edge[relType = "PUBLISHES_TO"], edge[relType = "SUBSCRIBES_TO"]',
          style: { "line-color": "#38bdf8", "target-arrow-color": "#38bdf8" },
        },
        {
          selector: 'edge[relType = "READS"], edge[relType = "DEPENDS_ON"], edge[relType = "MOUNTS_SECRET"]',
          style: { "line-style": "dashed" },
        },
        {
          selector: 'edge[severity = "warn"]',
          style: {
            label: "data(label)",
            width: 2,
            "line-color": "#d99b26",
            "target-arrow-color": "#d99b26",
            color: "#d99b26",
            "font-weight": 500,
          },
        },
        {
          selector: 'edge[severity = "critical"]',
          style: {
            label: "data(label)",
            width: 2.5,
            "line-color": "#e5484d",
            "target-arrow-color": "#e5484d",
            color: "#e5484d",
            "font-weight": 500,
          },
        },
      ],
      layout:
        layoutMode === "flow"
          ? { name: "preset", positions: flowPositions, padding: 44, fit: true }
          : {
              name: "cose",
              animate: false,
              nodeRepulsion: () => 32000,
              idealEdgeLength: () => 180,
              padding: 44,
            },
    });

    cy.fit(undefined, 44);

    cy.on("tap", "node", (evt) => {
      const data = evt.target.data();
      onSelectNode(data.id, data.kind);
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [elements, flowPositions, layoutMode, onSelectNode]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().unselect();
    cy.edges().removeClass("focused");
    if (!selectedNodeId) return;
    const target = cy.getElementById(selectedNodeId);
    if (target && target.length > 0) {
      target.select();
      target.connectedEdges().addClass("focused");
    }
  }, [selectedNodeId]);

  return (
    <div className="relative flex h-full flex-col bg-[#141415]">
      <div className="flex h-11 shrink-0 items-center justify-between gap-3 border-b border-[#ededed]/[0.08] px-4 text-xs">
        <span className="inline-flex items-center gap-2 text-[13px] font-medium text-[#ededed]">
          <Network className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
          <span>Topology</span>
        </span>

        <div className="flex items-center gap-2">
          <label className="flex cursor-pointer items-center gap-2 whitespace-nowrap text-[#a1a1a6] transition-colors duration-150 ease-out hover:text-[#ededed]">
            <input
              type="checkbox"
              checked={showDepends}
              onChange={(e) => setShowDepends(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-[#ededed]/[0.2] bg-[#19191b] accent-[#38bdf8] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#38bdf8]"
            />
            <span>Include infrastructure</span>
          </label>
          <button
            onClick={() => setLayoutMode((m) => (m === "flow" ? "cose" : "flow"))}
            className={`h-8 whitespace-nowrap rounded-lg border border-[#ededed]/[0.1] bg-[#232325] px-3 text-xs font-medium text-[#ededed] hover:border-[#ededed]/[0.18] ${TRANSITION_CTL}`}
          >
            Layout: {layoutMode === "flow" ? "Flow" : "Force"}
          </button>
          <button
            onClick={() => cyRef.current?.fit(undefined, 44)}
            className={`inline-flex h-8 whitespace-nowrap items-center gap-2 rounded-lg border border-[#ededed]/[0.1] bg-[#232325] px-3 text-xs font-medium text-[#ededed] hover:border-[#ededed]/[0.18] ${TRANSITION_CTL}`}
          >
            <Maximize2 className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
            <span>Fit</span>
          </button>
        </div>
      </div>

      <div className="relative min-h-0 flex-1">
        <div ref={containerRef} className="h-full w-full" />
        <div className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap items-center gap-4 rounded-lg border border-[#ededed]/[0.08] bg-[#0f0f10]/90 px-3 py-2 text-xs text-[#a1a1a6]">
          <span className="inline-flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-[#e5484d]" />
            Misconverged
          </span>
          <span className="inline-flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-[#d99b26]" />
            Warning
          </span>
          <span className="inline-flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-[#38bdf8]" />
            Topic
          </span>
          <span className="inline-flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-[#4cc38a]" />
            Table
          </span>
        </div>
      </div>
    </div>
  );
}
