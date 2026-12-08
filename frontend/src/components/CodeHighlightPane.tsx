import { GitBranch, FileCode2 } from "lucide-react";
import { Highlight, themes } from "prism-react-renderer";

interface CodeHighlightPaneProps {
  filePath: string | null;
  symbolName: string | null;
  lineRange: [number, number] | null;
  sourceCode: string | null;
  callGraphContext?: {
    callers: string[];
    callees: string[];
  } | null;
}

function inferPrismLanguage(filePath: string | null): string {
  if (!filePath) return "python";
  const lower = filePath.toLowerCase();
  if (lower.endsWith(".ts") || lower.endsWith(".tsx")) return "tsx";
  if (lower.endsWith(".js") || lower.endsWith(".jsx") || lower.endsWith(".mjs")) return "jsx";
  if (lower.endsWith(".html") || lower.endsWith(".htm") || lower.endsWith(".vue") || lower.endsWith(".svelte")) {
    return "markup";
  }
  if (lower.endsWith(".css") || lower.endsWith(".scss")) return "css";
  if (lower.endsWith(".java")) return "java";
  if (lower.endsWith(".go")) return "go";
  if (lower.endsWith(".c") || lower.endsWith(".h") || lower.endsWith(".cpp") || lower.endsWith(".hpp")) {
    return "cpp";
  }
  return "python";
}

export function CodeHighlightPane({
  filePath,
  symbolName,
  lineRange,
  sourceCode,
  callGraphContext,
}: CodeHighlightPaneProps) {
  const startLine = lineRange ? lineRange[0] : 1;
  const language = inferPrismLanguage(filePath);
  const callers = callGraphContext?.callers ?? [];
  const callees = callGraphContext?.callees ?? [];

  const shortCaller = callers[0]?.split("::").pop();
  const shortCallee = callees[0]?.split("::").pop();

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-slate-800 bg-[#0D1320]">
      {/* File Tab Header */}
      <div className="flex items-center justify-between border-b border-slate-800 bg-slate-950/70 px-4 py-2.5">
        <div className="flex items-center gap-2 font-mono text-xs text-slate-200">
          <FileCode2 className="h-4 w-4 text-cyan-400" />
          <span>{filePath || "repository/symbol"}</span>
          {lineRange && (
            <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] text-amber-300">
              L{lineRange[0]}–L{lineRange[1]}
            </span>
          )}
        </div>
        {symbolName && (
          <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 font-mono text-[11px] text-emerald-300">
            {symbolName}()
          </span>
        )}
      </div>

      {/* Call-Graph Breadcrumb */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-800/70 bg-slate-900/40 px-4 py-2 font-mono text-[11px] text-slate-400">
        <GitBranch className="h-3.5 w-3.5 text-emerald-400" />
        <span>Call Graph:</span>
        {shortCaller ? (
          <span className="text-slate-300">{shortCaller}() →</span>
        ) : (
          <span className="text-slate-500">entry →</span>
        )}
        <span className="font-semibold text-cyan-300">{symbolName || "target"}()</span>
        {shortCallee && <span className="text-slate-300">→ {shortCallee}()</span>}
      </div>

      {/* Highlighted Code Body */}
      <div className="flex-1 overflow-auto p-3 text-xs leading-6">
        {sourceCode ? (
          <Highlight
            theme={themes.nightOwl}
            code={sourceCode.trimEnd()}
            language={language}
          >
            {({ tokens, getLineProps, getTokenProps }) => (
              <pre className="m-0 bg-transparent font-mono">
                {tokens.map((line, i) => {
                  const actualLine = startLine + i;
                  return (
                    <div
                      key={i}
                      {...getLineProps({ line })}
                      className="flex rounded px-2 transition-colors hover:bg-slate-800/40"
                    >
                      <span className="mr-4 inline-block w-9 shrink-0 select-none text-right text-slate-600">
                        {actualLine}
                      </span>
                      <span className="whitespace-pre">
                        {line.map((token, key) => (
                          <span key={key} {...getTokenProps({ token })} />
                        ))}
                      </span>
                    </div>
                  );
                })}
              </pre>
            )}
          </Highlight>
        ) : (
          <div className="flex h-full items-center justify-center text-slate-500">
            No source snippet available for this turn.
          </div>
        )}
      </div>
    </div>
  );
}
