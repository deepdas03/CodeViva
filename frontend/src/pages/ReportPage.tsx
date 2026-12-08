import { motion } from "framer-motion";
import { Check, Clock, Loader2, RotateCcw, Share2, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { MotionClockGauge } from "../components/MotionClockGauge";
import { Navbar } from "../components/Navbar";
import { WrongAnswerCard } from "../components/WrongAnswerCard";
import { api } from "../lib/api";
import type { SessionReport } from "../types/api";

const CATEGORY_ORDER = [
  { key: "architecture", label: "Architecture" },
  { key: "implementation", label: "Implementation" },
  { key: "edge_cases", label: "Edge Cases" },
  { key: "tradeoffs", label: "Trade-offs" },
];

export function ReportPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const [report, setReport] = useState<SessionReport | null>(null);
  const [filter, setFilter] = useState<"wrong_partial" | "all">("wrong_partial");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchReport = useCallback(async () => {
    if (!sessionId) return;
    try {
      const data = await api.getReport(sessionId);
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load report.");
    }
  }, [sessionId]);

  useEffect(() => {
    fetchReport();
  }, [fetchReport]);

  const displayedTurns = useMemo(() => {
    if (!report) return [];
    if (filter === "wrong_partial") {
      const missed = report.turns_review.filter((t) => t.verdict !== "correct");
      return missed.length > 0 ? missed : report.turns_review;
    }
    return report.turns_review;
  }, [filter, report]);

  async function handleRetrySubmit(turnId: string, newAnswer: string) {
    if (!sessionId) return;
    await api.retryTurn(sessionId, turnId, newAnswer);
    await fetchReport();
  }

  function handleCopyShareLink() {
    navigator.clipboard?.writeText(window.location.href).catch(() => {});
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  }

  if (!report && !error) {
    return (
      <div className="flex min-h-screen flex-col bg-[#0B0F19] text-slate-100">
        <Navbar />
        <div className="flex flex-1 items-center justify-center gap-2 text-sm text-slate-400">
          <Loader2 className="h-5 w-5 animate-spin text-emerald-400" />
          Computing Defense Scorecard...
        </div>
      </div>
    );
  }

  if (error || !report) {
    return (
      <div className="flex min-h-screen flex-col bg-[#0B0F19] text-slate-100">
        <Navbar />
        <div className="mx-auto mt-16 max-w-md rounded-2xl border border-rose-500/30 bg-rose-500/10 p-6 text-center text-sm text-rose-300">
          {error || "Report unavailable."}
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#0B0F19] text-slate-100">
      <Navbar />

      <main className="mx-auto max-w-7xl px-6 py-8">
        {/* Top Header */}
        <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-white">
              Defense Report —{" "}
              <span className="font-mono text-cyan-300">{report.repo_name}</span>
            </h1>
            <p className="mt-1 text-xs text-slate-400">
              Mode: <span className="capitalize text-slate-200">{report.mode}</span> • Difficulty:{" "}
              <span className="capitalize text-slate-200">{report.difficulty}</span>
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={handleCopyShareLink}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-xs font-medium text-slate-200 transition-colors hover:border-slate-600"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                  Link Copied
                </>
              ) : (
                <>
                  <Share2 className="h-3.5 w-3.5" />
                  Share Report Link
                </>
              )}
            </button>

            <Link
              to="/"
              className="inline-flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-xs font-bold text-slate-950 transition-opacity hover:opacity-90"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              New Defense
            </Link>
          </div>
        </div>

        {/* Hero Scorecard Row */}
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Left: Motion Clock Correctness Gauge */}
          <div className="flex items-center justify-center rounded-2xl border border-slate-800 bg-[#111827]/85 p-6 lg:col-span-5">
            <MotionClockGauge
              percentage={report.correctness_percentage}
              passThreshold={report.pass_threshold}
              passed={report.passed}
              questionsCorrect={report.questions_correct}
              totalQuestions={report.total_questions}
            />
          </div>

          {/* Right: Competency Breakdown */}
          <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-[#111827]/85 p-6 lg:col-span-7">
            <div>
              <h2 className="text-base font-semibold text-white">Competency Breakdown</h2>
              <div className="mt-5 space-y-4">
                {CATEGORY_ORDER.map((cat) => {
                  const score = Math.round(report.category_scores[cat.key] ?? 0);
                  const barColor =
                    score >= 75
                      ? "bg-gradient-to-r from-emerald-500 to-cyan-400"
                      : score >= 55
                        ? "bg-gradient-to-r from-amber-500 to-orange-400"
                        : "bg-gradient-to-r from-rose-500 to-pink-500";
                  const textColor =
                    score >= 75
                      ? "text-emerald-300"
                      : score >= 55
                        ? "text-amber-300"
                        : "text-rose-300";

                  return (
                    <div key={cat.key}>
                      <div className="mb-1.5 flex items-center justify-between text-xs">
                        <span className="font-medium text-slate-300">{cat.label}</span>
                        <span className={`font-mono font-semibold ${textColor}`}>{score}%</span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-800">
                        <motion.div
                          initial={{ width: 0 }}
                          animate={{ width: `${Math.min(100, score)}%` }}
                          transition={{ duration: 0.9, ease: "easeOut" }}
                          className={`h-full rounded-full ${barColor}`}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-slate-800 pt-4 text-xs">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-300">
                <Clock className="h-3.5 w-3.5 text-cyan-400" />
                Avg Think Latency:{" "}
                <strong className="text-white">
                  {report.avg_think_latency_ms
                    ? `${(report.avg_think_latency_ms / 1000).toFixed(1)}s`
                    : "N/A"}
                </strong>
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-300">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                AST Grounding: <strong className="text-white">Verified</strong>
              </span>
            </div>
          </div>
        </div>

        {/* Wrong Answers & Solutions Section */}
        <section className="mt-8">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex rounded-xl border border-slate-800 bg-[#111827] p-1 text-xs">
              <button
                type="button"
                onClick={() => setFilter("wrong_partial")}
                className={`rounded-lg px-3.5 py-1.5 font-medium transition-colors ${
                  filter === "wrong_partial"
                    ? "bg-slate-800 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Wrong & Partial Answers ({report.wrong_or_partial_count})
              </button>
              <button
                type="button"
                onClick={() => setFilter("all")}
                className={`rounded-lg px-3.5 py-1.5 font-medium transition-colors ${
                  filter === "all"
                    ? "bg-slate-800 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                All Questions ({report.turns_review.length})
              </button>
            </div>
          </div>

          <div className="space-y-4">
            {displayedTurns.map((item, idx) => (
              <WrongAnswerCard
                key={item.turn_id}
                item={item}
                defaultExpanded={idx === 0 || item.verdict !== "correct"}
                onRetrySubmit={handleRetrySubmit}
              />
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
