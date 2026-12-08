import { AnimatePresence, motion } from "framer-motion";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Code2,
  Lightbulb,
  Loader2,
  RotateCcw,
  Send,
} from "lucide-react";
import { Highlight, themes } from "prism-react-renderer";
import { useState } from "react";

import type { TurnReviewItem } from "../types/api";

interface WrongAnswerCardProps {
  item: TurnReviewItem;
  defaultExpanded?: boolean;
  onRetrySubmit: (turnId: string, newAnswer: string) => Promise<void>;
}

export function WrongAnswerCard({
  item,
  defaultExpanded = false,
  onRetrySubmit,
}: WrongAnswerCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [showRetryBox, setShowRetryBox] = useState(false);
  const [retryText, setRetryText] = useState("");
  const [retrying, setRetrying] = useState(false);

  const badgeStyle =
    item.verdict === "correct"
      ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
      : item.verdict === "partial"
        ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
        : "border-rose-500/40 bg-rose-500/15 text-rose-300";

  const borderAccent =
    item.verdict === "correct"
      ? "border-l-emerald-500"
      : item.verdict === "partial"
        ? "border-l-amber-500"
        : "border-l-rose-500";

  const verdictLabel =
    item.verdict === "correct"
      ? "Correct"
      : item.verdict === "partial"
        ? "Partial"
        : "Incorrect";

  async function handleRetry(e: React.FormEvent) {
    e.preventDefault();
    if (!retryText.trim() || retrying) return;
    setRetrying(true);
    try {
      await onRetrySubmit(item.turn_id, retryText.trim());
      setRetryText("");
      setShowRetryBox(false);
    } finally {
      setRetrying(false);
    }
  }

  return (
    <div
      className={`overflow-hidden rounded-2xl border border-slate-800 border-l-4 ${borderAccent} bg-[#111827]/85`}
    >
      {/* Header */}
      <div
        role="button"
        tabIndex={0}
        onClick={() => setExpanded((prev) => !prev)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") setExpanded((prev) => !prev);
        }}
        className="flex cursor-pointer flex-wrap items-center justify-between gap-3 px-5 py-4 transition-colors hover:bg-slate-900/60"
      >
        <div className="flex flex-wrap items-center gap-2.5">
          <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badgeStyle}`}>
            {verdictLabel} • {item.turn_score}%
          </span>

          {item.ideal_solution?.code_reference && (
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-0.5 font-mono text-xs text-slate-300">
              <Code2 className="h-3.5 w-3.5 text-cyan-400" />
              {item.ideal_solution.code_reference}
            </span>
          )}

          <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] capitalize text-slate-400">
            {item.category.replace("_", " ")}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {item.verdict !== "correct" && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setExpanded(true);
                setShowRetryBox((v) => !v);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-emerald-500/50 hover:text-emerald-300"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Retry Question
            </button>
          )}
          {expanded ? (
            <ChevronUp className="h-4 w-4 text-slate-400" />
          ) : (
            <ChevronDown className="h-4 w-4 text-slate-400" />
          )}
        </div>
      </div>

      {/* Question Summary */}
      <div className="border-t border-slate-800/60 bg-slate-950/30 px-5 py-3 text-sm font-medium text-slate-200">
        {item.question}
      </div>

      <AnimatePresence initial={false}>
        {expanded && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22 }}
            className="overflow-hidden border-t border-slate-800/80"
          >
            <div className="grid gap-5 p-5 lg:grid-cols-2">
              {/* Left Column: Candidate Answer & Detected Gaps */}
              <div className="space-y-4">
                <div>
                  <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Your Answer
                  </h4>
                  <blockquote className="rounded-xl border border-slate-800 bg-[#0B0F19] p-3.5 text-sm italic text-slate-300">
                    "{item.user_answer_transcript || "No answer recorded"}"
                  </blockquote>
                </div>

                {item.why_it_was_wrong.length > 0 && (
                  <div>
                    <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-rose-300">
                      Gaps Detected
                    </h4>
                    <ul className="space-y-2">
                      {item.why_it_was_wrong.map((gap, idx) => (
                        <li
                          key={idx}
                          className="flex items-start gap-2 text-xs leading-relaxed text-slate-300"
                        >
                          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                          <span>{gap}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              {/* Right Column: Ideal Model Solution + Grounded Code Snippet */}
              <div className="space-y-4">
                <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4">
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-emerald-300">
                    <Lightbulb className="h-3.5 w-3.5" />
                    Model Solution
                  </div>
                  <p className="text-xs leading-relaxed text-emerald-100">
                    {item.ideal_solution?.summary}
                  </p>

                  {item.ideal_solution?.key_points_to_hit?.length > 0 && (
                    <ul className="mt-3 space-y-1.5 border-t border-emerald-500/20 pt-2.5">
                      {item.ideal_solution.key_points_to_hit.map((pt, idx) => (
                        <li
                          key={idx}
                          className="flex items-start gap-2 text-[11px] text-emerald-200/90"
                        >
                          <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-400" />
                          <span>{pt}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {item.source_code && (
                  <div className="max-h-48 overflow-auto rounded-xl border border-slate-800 bg-[#0B0F19] p-3 text-[11px]">
                    <Highlight
                      theme={themes.nightOwl}
                      code={item.source_code.trimEnd()}
                      language={item.file_path?.endsWith(".ts") ? "tsx" : "python"}
                    >
                      {({ tokens, getLineProps, getTokenProps }) => (
                        <pre className="m-0 bg-transparent font-mono">
                          {tokens.slice(0, 14).map((line, i) => (
                            <div key={i} {...getLineProps({ line })} className="flex">
                              <span className="mr-3 w-7 shrink-0 select-none text-right text-slate-600">
                                {(item.line_range?.[0] ?? 1) + i}
                              </span>
                              <span className="whitespace-pre">
                                {line.map((token, key) => (
                                  <span key={key} {...getTokenProps({ token })} />
                                ))}
                              </span>
                            </div>
                          ))}
                        </pre>
                      )}
                    </Highlight>
                  </div>
                )}
              </div>
            </div>

            {/* Inline Retry Form */}
            {showRetryBox && (
              <form
                onSubmit={handleRetry}
                className="border-t border-slate-800 bg-slate-950/60 px-5 py-4"
              >
                <label className="mb-2 block text-xs font-medium text-slate-300">
                  Re-answer this question using the model solution hints:
                </label>
                <div className="flex flex-col gap-2.5 sm:flex-row">
                  <input
                    type="text"
                    required
                    value={retryText}
                    onChange={(e) => setRetryText(e.target.value)}
                    placeholder="Type your improved explanation..."
                    className="flex-1 rounded-xl border border-slate-700 bg-[#0B0F19] px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none focus:border-emerald-500/70"
                  />
                  <button
                    type="submit"
                    disabled={retrying}
                    className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2.5 text-xs font-bold text-slate-950 transition-opacity hover:opacity-90 disabled:opacity-50"
                  >
                    {retrying ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Send className="h-3.5 w-3.5" />
                    )}
                    Re-grade Answer
                  </button>
                </div>
              </form>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
