import { useEffect, useRef, useState } from "react";
import mermaid from "mermaid";
import { Code, Copy, Download, Workflow } from "lucide-react";

interface MermaidViewProps {
  code: string;
  env: string;
}

const TRANSITION_CTL =
  "transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#38bdf8]";

mermaid.initialize({
  startOnLoad: false,
  theme: "base",
  securityLevel: "loose",
  flowchart: {
    curve: "basis",
    padding: 16,
    nodeSpacing: 40,
    rankSpacing: 52,
  },
  themeVariables: {
    darkMode: true,
    background: "#141415",
    mainBkg: "#19191b",
    nodeBorder: "#38bdf8",
    primaryColor: "#19191b",
    primaryTextColor: "#ededed",
    primaryBorderColor: "#333338",
    secondaryColor: "#232325",
    tertiaryColor: "#141415",
    lineColor: "#63636a",
    textColor: "#a1a1a6",
    clusterBkg: "#111113",
    clusterBorder: "#27272a",
    titleColor: "#ededed",
    edgeLabelBackground: "#141415",
    fontFamily: '"IBM Plex Sans", ui-sans-serif, system-ui, sans-serif',
    fontSize: "13px",
  },
});

export default function MermaidView({ code, env }: MermaidViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [svgOutput, setSvgOutput] = useState("");
  const [showRaw, setShowRaw] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (!code.trim()) return;

    const renderId = `driftgraph_mmd_${Date.now()}`;
    mermaid
      .render(renderId, code)
      .then(({ svg }) => {
        if (cancelled) return;
        setError(null);
        setSvgOutput(svg);
        if (containerRef.current) {
          containerRef.current.innerHTML = svg;
        }
      })
      .catch((err) => {
        if (!cancelled) setError(String(err));
      });

    return () => {
      cancelled = true;
    };
  }, [code]);

  const downloadFile = (content: string, filename: string, mime: string) => {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="flex h-full flex-col bg-[#141415]">
      <div className="flex min-h-11 shrink-0 flex-wrap items-center justify-between gap-3 border-b border-[#ededed]/[0.08] px-4 py-2 text-xs">
        <div className="flex items-center gap-2 text-[13px] font-medium text-[#ededed]">
          <Workflow className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
          <span>Architecture diagram</span>
          <span className="font-mono text-xs font-normal text-[#85858b]">env: {env}</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => {
              navigator.clipboard.writeText(code);
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            }}
            className={`inline-flex h-8 items-center gap-2 rounded-lg border border-[#ededed]/[0.1] bg-[#232325] px-3 font-medium text-[#ededed] hover:border-[#ededed]/[0.18] ${TRANSITION_CTL}`}
          >
            <Copy className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
            <span>{copied ? "Copied" : "Copy .mmd"}</span>
          </button>
          <button
            onClick={() => downloadFile(code, `driftgraph-${env}.mmd`, "text/plain")}
            className={`inline-flex h-8 items-center gap-2 rounded-lg border border-[#ededed]/[0.1] bg-[#232325] px-3 font-medium text-[#ededed] hover:border-[#ededed]/[0.18] ${TRANSITION_CTL}`}
          >
            <Download className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
            <span>.mmd</span>
          </button>
          <button
            onClick={() => downloadFile(svgOutput, `driftgraph-${env}.svg`, "image/svg+xml")}
            disabled={!svgOutput}
            className={`inline-flex h-8 items-center gap-2 rounded-lg border border-[#ededed]/[0.1] bg-[#232325] px-3 font-medium text-[#ededed] hover:border-[#ededed]/[0.18] disabled:opacity-40 ${TRANSITION_CTL}`}
          >
            <Download className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
            <span>.svg</span>
          </button>
          <button
            onClick={() => setShowRaw((v) => !v)}
            className={`inline-flex h-8 items-center gap-2 rounded-lg border border-[#ededed]/[0.1] bg-[#232325] px-3 font-medium text-[#ededed] hover:border-[#ededed]/[0.18] ${TRANSITION_CTL}`}
          >
            <Code className="h-4 w-4 text-[#85858b]" strokeWidth={1.5} />
            <span>{showRaw ? "Diagram" : "Source"}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="m-4 rounded-lg border border-[#e5484d]/30 bg-[#1d1516] p-3 text-xs text-[#ededed]">
          Mermaid render error: {error}
        </div>
      )}

      {showRaw ? (
        <pre className="flex-1 overflow-auto p-4 font-mono text-xs leading-5 text-[#a1a1a6]">
          {code}
        </pre>
      ) : (
        <div ref={containerRef} className="flex-1 overflow-auto p-4 [&_svg]:mx-auto" />
      )}
    </div>
  );
}
