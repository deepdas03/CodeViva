import { motion } from "framer-motion";
import {
  Clock,
  GitFork,
  Loader2,
  Mic,
  Send,
  Sparkles,
  Terminal,
  Volume2,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { CodeHighlightPane } from "../components/CodeHighlightPane";
import { Navbar } from "../components/Navbar";
import { VoiceRecorder } from "../components/VoiceRecorder";
import { api, resolveApiUrl } from "../lib/api";
import type {
  TurnEvaluation,
  VivaMode,
  VivaSessionDetail,
  VivaTurnPayload,
} from "../types/api";

function highlightGlossaryTerms(text: string, glossary: string[]) {
  if (!glossary.length) return text;
  const escaped = glossary
    .filter((t) => t.length > 2)
    .slice(0, 25)
    .map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!escaped.length) return text;

  const regex = new RegExp(`\\b(${escaped.join("|")})\\b`, "g");
  const parts = text.split(regex);
  const termSet = new Set(glossary);

  return parts.map((part, idx) =>
    termSet.has(part) ? (
      <span
        key={idx}
        className="mx-0.5 rounded bg-slate-800 px-1.5 py-0.5 font-mono text-xs text-cyan-300 ring-1 ring-slate-700"
      >
        {part}
      </span>
    ) : (
      <span key={idx}>{part}</span>
    ),
  );
}

export function VivaRoomPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();

  const [session, setSession] = useState<VivaSessionDetail | null>(null);
  const [currentTurn, setCurrentTurn] = useState<VivaTurnPayload | null>(null);
  const [inputMode, setInputMode] = useState<VivaMode>("voice");
  const [textAnswer, setTextAnswer] = useState("");
  const [liveTranscript, setLiveTranscript] = useState("");
  const [lastEvaluation, setLastEvaluation] = useState<TurnEvaluation | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const turnStartedAtRef = useRef<number>(Date.now());
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    if (!sessionId) return;
    let active = true;

    (async () => {
      try {
        const detail = await api.getSession(sessionId);
        if (!active) return;
        if (detail.state === "completed") {
          navigate(`/report/${sessionId}`, { replace: true });
          return;
        }
        setSession(detail);
        setCurrentTurn(detail.current_turn);
        setInputMode(detail.mode);
        turnStartedAtRef.current = Date.now();
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load viva session.");
        }
      }
    })();

    return () => {
      active = false;
    };
  }, [navigate, sessionId]);

  useEffect(() => {
    const timer = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (currentTurn?.question_audio_path && audioRef.current) {
      audioRef.current.src = resolveApiUrl(currentTurn.question_audio_path);
      audioRef.current.play().catch(() => {
        // Browser autoplay might require user gesture
      });
    }
  }, [currentTurn]);

  const formattedTime = useMemo(() => {
    const mins = Math.floor(elapsedSec / 60)
      .toString()
      .padStart(2, "0");
    const secs = (elapsedSec % 60).toString().padStart(2, "0");
    return `${mins}:${secs}`;
  }, [elapsedSec]);

  async function handleTextSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!sessionId || !textAnswer.trim() || submitting) return;
    const thinkMs = Date.now() - turnStartedAtRef.current;
    setError(null);
    setSubmitting(true);
    setLiveTranscript(textAnswer.trim());

    try {
      const res = await api.submitTextAnswer(sessionId, textAnswer.trim(), thinkMs);
      setLastEvaluation(res.evaluation);
      setTextAnswer("");
      if (res.completed) {
        navigate(`/report/${sessionId}`);
        return;
      }
      setCurrentTurn(res.next_turn);
      turnStartedAtRef.current = Date.now();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit answer.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleAudioCaptured(blob: Blob) {
    if (!sessionId || submitting) return;
    const thinkMs = Date.now() - turnStartedAtRef.current;
    setError(null);
    setSubmitting(true);

    try {
      const res = await api.submitAudioAnswer(sessionId, blob, thinkMs);
      setLiveTranscript(res.transcript);
      setLastEvaluation(res.evaluation);
      if (res.completed) {
        navigate(`/report/${sessionId}`);
        return;
      }
      setCurrentTurn(res.next_turn);
      turnStartedAtRef.current = Date.now();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Audio transcription failed.");
    } finally {
      setSubmitting(false);
    }
  }

  if (!session && !error) {
    return (
      <div className="flex min-h-screen flex-col bg-[#0B0F19] text-slate-100">
        <Navbar />
        <div className="flex flex-1 items-center justify-center gap-2 text-sm text-slate-400">
          <Loader2 className="h-5 w-5 animate-spin text-emerald-400" />
          Loading Viva Room...
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-[#0B0F19] text-slate-100">
      <Navbar />

      {/* Top Viva Status Bar */}
      <div className="border-b border-slate-800/80 bg-[#0E1422] px-6 py-3">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1 font-mono text-xs text-slate-200">
              <GitFork className="h-3.5 w-3.5 text-cyan-400" />
              {session?.repo_name}
            </span>

            <span className="text-xs font-medium text-slate-300">
              Question {(currentTurn?.turn_index ?? 0) + 1} • Target {session?.total_questions}
            </span>

            {currentTurn?.probe_type === "followup" ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-3 py-0.5 text-xs font-medium text-amber-300">
                <Sparkles className="h-3 w-3" />
                Adaptive Follow-Up Probe
              </span>
            ) : (
              <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-0.5 text-xs font-medium capitalize text-emerald-300">
                {currentTurn?.probe_type.replace("_", " ")} • {currentTurn?.category}
              </span>
            )}
          </div>

          <div className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-1 font-mono text-xs text-slate-300">
            <Clock className="h-3.5 w-3.5 text-slate-400" />
            {formattedTime}
          </div>
        </div>
      </div>

      {/* Main Split-Pane Workspace */}
      <main className="mx-auto grid w-full max-w-7xl flex-1 gap-5 p-6 lg:grid-cols-12">
        {/* Left Pane: AST Code Viewer */}
        <div className="h-[520px] lg:col-span-6 lg:h-[calc(100vh-180px)]">
          <CodeHighlightPane
            filePath={currentTurn?.file_path ?? null}
            symbolName={currentTurn?.symbol_name ?? null}
            lineRange={currentTurn?.line_range ?? null}
            sourceCode={currentTurn?.source_code ?? null}
            callGraphContext={currentTurn?.call_graph_context}
          />
        </div>

        {/* Right Pane: Examiner + Transcript + Mic / Text Controls */}
        <div className="flex flex-col gap-4 lg:col-span-6">
          <audio ref={audioRef} className="hidden" />

          {/* AI Examiner Card */}
          <motion.div
            key={currentTurn?.id}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            className="rounded-2xl border border-slate-800 bg-[#111827]/90 p-5 shadow-lg"
          >
            <div className="mb-3 flex items-center justify-between">
              <span className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs font-semibold text-cyan-300">
                <Volume2 className="h-3.5 w-3.5" />
                AI Examiner
              </span>
              {currentTurn?.question_audio_path && (
                <button
                  type="button"
                  onClick={() => audioRef.current?.play().catch(() => {})}
                  className="text-xs text-slate-400 transition-colors hover:text-cyan-300"
                >
                  Replay audio
                </button>
              )}
            </div>
            <p className="text-base leading-relaxed text-slate-100">
              {currentTurn?.question_text}
            </p>
          </motion.div>

          {/* Live AST-Primed Transcript / Last Turn Feedback */}
          <div className="flex-1 rounded-2xl border border-slate-800 bg-[#0E1422] p-5">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Live AST-Primed Transcript
              </span>
              {lastEvaluation && (
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                    lastEvaluation.verdict === "correct"
                      ? "bg-emerald-500/15 text-emerald-300"
                      : lastEvaluation.verdict === "partial"
                        ? "bg-amber-500/15 text-amber-300"
                        : "bg-rose-500/15 text-rose-300"
                  }`}
                >
                  Last turn: {lastEvaluation.verdict} ({lastEvaluation.turn_score}%)
                </span>
              )}
            </div>

            {liveTranscript ? (
              <p className="text-sm leading-relaxed text-slate-200">
                {highlightGlossaryTerms(liveTranscript, session?.stt_glossary ?? [])}
              </p>
            ) : (
              <p className="text-sm text-slate-500">
                Your spoken or typed defense will appear here with highlighted repository symbols...
              </p>
            )}

            {error && (
              <p className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                {error}
              </p>
            )}
          </div>

          {/* Input Dock (Voice Mic or Text Mode) */}
          <div className="rounded-2xl border border-slate-800 bg-[#111827]/95 p-5">
            <div className="mb-4 flex items-center justify-between">
              <span className="text-xs font-medium text-slate-400">
                {inputMode === "voice" ? "Voice Answer Mode" : "Text Answer Mode"}
              </span>
              <button
                type="button"
                onClick={() => setInputMode(inputMode === "voice" ? "text" : "voice")}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 transition-colors hover:border-slate-600 hover:text-white"
              >
                {inputMode === "voice" ? (
                  <>
                    <Terminal className="h-3.5 w-3.5 text-cyan-400" />
                    Switch to Text
                  </>
                ) : (
                  <>
                    <Mic className="h-3.5 w-3.5 text-emerald-400" />
                    Switch to Voice
                  </>
                )}
              </button>
            </div>

            {inputMode === "voice" ? (
              <VoiceRecorder
                disabled={!currentTurn}
                isProcessing={submitting}
                onAudioCaptured={handleAudioCaptured}
              />
            ) : (
              <form onSubmit={handleTextSubmit} className="space-y-3">
                <textarea
                  rows={3}
                  required
                  value={textAnswer}
                  onChange={(e) => setTextAnswer(e.target.value)}
                  placeholder="Explain the execution flow, error handling, and trade-offs in your own words..."
                  className="w-full rounded-xl border border-slate-700/80 bg-[#0B0F19] p-3 text-sm text-white placeholder-slate-500 outline-none focus:border-emerald-500/70"
                />
                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={submitting || !textAnswer.trim()}
                    className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald-400 to-cyan-400 px-5 py-2.5 text-sm font-semibold text-slate-950 transition-opacity hover:opacity-90 disabled:opacity-50"
                  >
                    {submitting ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        Grading...
                      </>
                    ) : (
                      <>
                        <Send className="h-4 w-4" />
                        Submit Answer
                      </>
                    )}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
