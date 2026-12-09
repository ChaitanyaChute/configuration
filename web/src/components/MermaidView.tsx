import { useEffect, useRef, useState } from "react";
import mermaid from "mermaid";
import { Code, Copy, Download } from "lucide-react";

interface MermaidViewProps {
  code: string;
  env: string;
}

mermaid.initialize({
  startOnLoad: false,
  theme: "dark",
  securityLevel: "loose",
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
    <div className="flex h-full flex-col bg-slate-950">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2 text-xs">
        <span className="font-medium text-cyan-300">
          Living Mermaid Architecture Diagram (env: {env})
        </span>
        <div className="flex items-center gap-2">
          <button
            onClick={() => {
              navigator.clipboard.writeText(code);
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            }}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 hover:bg-slate-800"
          >
            <Copy className="h-3 w-3" /> {copied ? "Copied!" : "Copy .mmd"}
          </button>
          <button
            onClick={() => downloadFile(code, `driftgraph-${env}.mmd`, "text/plain")}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 hover:bg-slate-800"
          >
            <Download className="h-3 w-3" /> .mmd
          </button>
          <button
            onClick={() => downloadFile(svgOutput, `driftgraph-${env}.svg`, "image/svg+xml")}
            disabled={!svgOutput}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 hover:bg-slate-800 disabled:opacity-40"
          >
            <Download className="h-3 w-3" /> .svg
          </button>
          <button
            onClick={() => setShowRaw((v) => !v)}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 hover:bg-slate-800"
          >
            <Code className="h-3 w-3" /> {showRaw ? "Diagram" : "Source"}
          </button>
        </div>
      </div>

      {error && (
        <div className="m-3 rounded border border-red-800 bg-red-950/60 p-3 text-xs text-red-200">
          Mermaid render error: {error}
        </div>
      )}

      {showRaw ? (
        <pre className="flex-1 overflow-auto p-4 font-mono text-xs text-slate-300">{code}</pre>
      ) : (
        <div ref={containerRef} className="flex-1 overflow-auto p-4" />
      )}
    </div>
  );
}
