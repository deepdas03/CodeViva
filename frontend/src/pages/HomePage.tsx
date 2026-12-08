import { motion } from "framer-motion";
import {
  ArrowRight,
  CheckCircle2,
  FolderGit2,
  Github,
  Loader2,
  Mic,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { GitHubRepoPickerModal } from "../components/GitHubRepoPickerModal";
import { Navbar } from "../components/Navbar";
import { api } from "../lib/api";
import type { ProjectDetail, VivaDifficulty, VivaMode } from "../types/api";

const SAMPLE_REPOS = [
  {
    title: "FastAPI Asyncer",
    language: "Python",
    url: "https://github.com/fastapi/asyncer",
    desc: "Clean async/anyio concurrency helpers in Python — great for architecture & edge-case probing.",
  },
  {
    title: "Pydantic Settings",
    language: "Python",
    url: "https://github.com/pydantic/pydantic-settings",
    desc: "Typed config & environment validation library with rich class/method AST graphs.",
  },
  {
    title: "Hono Web Framework",
    language: "TypeScript",
    url: "https://github.com/honojs/hono",
    desc: "Lightweight TypeScript routing & middleware engine ideal for blast-radius questions.",
  },
];

const PIPELINE_STEPS = [
  { key: "cloning", label: "1. Git Clone" },
  { key: "parsing_ast", label: "2. Tree-sitter AST" },
  { key: "building_graph", label: "3. Call Graph" },
  { key: "ready", label: "4. Viva Ready" },
];

function getStepIndex(status: string | null): number {
  if (!status) return -1;
  if (status === "pending" || status === "cloning" || status === "analyzing_git") return 0;
  if (status === "parsing_ast") return 1;
  if (status === "building_graph" || status === "storing_symbols") return 2;
  if (status === "ready") return 3;
  return -1;
}

export function HomePage() {
  const navigate = useNavigate();
  const [repoUrl, setRepoUrl] = useState("");
  const [mode, setMode] = useState<VivaMode>("voice");
  const [difficulty, setDifficulty] = useState<VivaDifficulty>("strict");
  const [numQuestions, setNumQuestions] = useState<number>(5);
  const [pickerOpen, setPickerOpen] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [activeProject, setActiveProject] = useState<ProjectDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [backendState, setBackendState] = useState<"checking" | "waking" | "ready" | "offline">(
    "checking",
  );

  // Wake up Render free-tier backend immediately when visitor opens the page
  useEffect(() => {
    let active = true;
    const wakeTimer = window.setTimeout(() => {
      if (active) setBackendState((prev) => (prev === "checking" ? "waking" : prev));
    }, 1200);

    (async () => {
      try {
        await api.healthCheck();
        if (active) setBackendState("ready");
      } catch {
        // Retry once in case cold-start connection timed out mid-boot
        try {
          await new Promise((r) => setTimeout(r, 2500));
          await api.healthCheck();
          if (active) setBackendState("ready");
        } catch {
          if (active) setBackendState("offline");
        }
      } finally {
        window.clearTimeout(wakeTimer);
      }
    })();

    return () => {
      active = false;
      window.clearTimeout(wakeTimer);
    };
  }, []);

  async function launchDefense(targetUrl: string) {
    setError(null);
    setSubmitting(true);
    setActiveProject(null);
    try {
      const created = await api.submitProject(targetUrl);
      const detail = await api.getProject(created.id);
      setActiveProject(detail);
    } catch (err) {
      setSubmitting(false);
      setError(err instanceof Error ? err.message : "Failed to submit repository.");
    }
  }

  useEffect(() => {
    if (!activeProject) return;
    if (activeProject.status === "failed") {
      setSubmitting(false);
      setError(activeProject.status_message || "Repository ingestion failed.");
      return;
    }

    if (activeProject.status === "ready") {
      if (activeProject.symbol_count === 0) {
        setSubmitting(false);
        setError(
          "No supported source code symbols were found in this repository. Try a repository with Python, JS/TS, HTML/CSS, Java, Go, C/C++, or Jupyter files.",
        );
        return;
      }
      let cancelled = false;
      (async () => {
        try {
          const session = await api.startSession({
            project_id: activeProject.id,
            mode,
            difficulty,
            num_questions: numQuestions,
          });
          if (!cancelled) {
            navigate(`/viva/${session.session_id}`);
          }
        } catch (err) {
          if (!cancelled) {
            setSubmitting(false);
            setError(err instanceof Error ? err.message : "Failed to start viva session.");
          }
        }
      })();
      return () => {
        cancelled = true;
      };
    }

    const timer = window.setTimeout(async () => {
      try {
        const updated = await api.getProject(activeProject.id);
        setActiveProject(updated);
      } catch {
        // retry on next tick
      }
    }, 1000);

    return () => window.clearTimeout(timer);
  }, [activeProject, difficulty, mode, navigate, numQuestions]);

  const currentStepIdx = getStepIndex(activeProject?.status ?? null);

  return (
    <div className="min-h-screen bg-[#0B0F19] text-slate-100">
      <Navbar />

      <main className="relative mx-auto max-w-6xl px-6 pt-12 pb-20">
        {/* Hero */}
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className="text-center"
        >
          <h1 className="text-4xl font-extrabold tracking-tight text-white sm:text-5xl">
            Defend Your Code.{" "}
            <span className="bg-gradient-to-r from-emerald-400 to-cyan-400 bg-clip-text text-transparent">
              Prove You Built It.
            </span>
          </h1>
          <p className="mx-auto mt-4 max-w-2xl text-base text-slate-400 sm:text-lg">
            Paste any GitHub repository or pick from your GitHub profile for a voice or text oral
            defense grounded in your AST, git history, and call graph.
          </p>

          {backendState !== "checking" && (
            <div className="mt-4 inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-900/80 px-3 py-1 text-xs text-slate-300">
              <span
                className={`h-2 w-2 rounded-full ${
                  backendState === "ready"
                    ? "bg-emerald-400"
                    : backendState === "waking"
                      ? "animate-pulse bg-amber-400"
                      : "bg-rose-400"
                }`}
              />
              <span>
                {backendState === "ready"
                  ? "Backend engine online"
                  : backendState === "waking"
                    ? "Waking up backend server (~30s on free tier)..."
                    : "Backend unreachable right now — try refreshing in a few seconds"}
              </span>
            </div>
          )}
        </motion.div>

        {/* Central Glass Input Card */}
        <div className="relative mx-auto mt-10 max-w-3xl">
          <div className="pointer-events-none absolute -inset-1 rounded-3xl bg-gradient-to-r from-emerald-500/20 via-cyan-500/20 to-emerald-500/20 blur-2xl" />

          <div className="relative rounded-2xl border border-slate-800 bg-[#111827]/95 p-5 shadow-2xl backdrop-blur-md sm:p-6">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (repoUrl.trim()) launchDefense(repoUrl.trim());
              }}
              className="space-y-4"
            >
              {/* URL Input + Connect GitHub Profile Popup Trigger */}
              <div className="flex flex-col gap-2.5 sm:flex-row">
                <div className="relative flex-1">
                  <Github className="pointer-events-none absolute top-3.5 left-3.5 h-5 w-5 text-slate-500" />
                  <input
                    type="url"
                    required
                    value={repoUrl}
                    onChange={(e) => setRepoUrl(e.target.value)}
                    placeholder="https://github.com/username/repository"
                    className="w-full rounded-xl border border-slate-700/80 bg-[#0B0F19] py-3 pr-3.5 pl-11 font-mono text-sm text-white placeholder-slate-500 outline-none transition-colors focus:border-emerald-500/70"
                  />
                </div>

                <button
                  type="button"
                  onClick={() => setPickerOpen(true)}
                  className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-cyan-500/35 bg-cyan-500/10 px-4 py-3 text-sm font-medium text-cyan-300 transition-colors hover:bg-cyan-500/20"
                >
                  <FolderGit2 className="h-4 w-4" />
                  <span>Integrate GitHub Profile</span>
                </button>
              </div>

              {/* Controls Row */}
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2.5">
                  {/* Voice / Text Mode Pill */}
                  <div className="inline-flex rounded-xl border border-slate-800 bg-[#0B0F19] p-1 text-xs">
                    <button
                      type="button"
                      onClick={() => setMode("voice")}
                      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors ${
                        mode === "voice"
                          ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <Mic className="h-3.5 w-3.5" />
                      Voice Mode (Mic)
                    </button>
                    <button
                      type="button"
                      onClick={() => setMode("text")}
                      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors ${
                        mode === "text"
                          ? "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <Terminal className="h-3.5 w-3.5" />
                      Text Mode
                    </button>
                  </div>

                  {/* Difficulty */}
                  <select
                    value={difficulty}
                    onChange={(e) => setDifficulty(e.target.value as VivaDifficulty)}
                    className="rounded-xl border border-slate-800 bg-[#0B0F19] px-3 py-2 text-xs font-medium text-slate-200 outline-none focus:border-slate-600"
                  >
                    <option value="strict">Strict Viva (70% Pass)</option>
                    <option value="practice">Practice Mode (60% Pass)</option>
                  </select>

                  {/* Question Count */}
                  <select
                    value={numQuestions}
                    onChange={(e) => setNumQuestions(Number(e.target.value))}
                    className="rounded-xl border border-slate-800 bg-[#0B0F19] px-3 py-2 text-xs font-medium text-slate-200 outline-none focus:border-slate-600"
                  >
                    <option value={3}>3 Questions</option>
                    <option value={5}>5 Questions</option>
                    <option value={7}>7 Questions</option>
                  </select>
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald-400 to-cyan-400 px-6 py-2.5 text-sm font-bold text-slate-950 shadow-lg shadow-emerald-500/20 transition-all hover:brightness-110 disabled:opacity-60"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Analyzing Repo...
                    </>
                  ) : (
                    <>
                      <ShieldCheck className="h-4 w-4" />
                      Start Defense
                    </>
                  )}
                </button>
              </div>
            </form>

            {error && (
              <div className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
                {error}
              </div>
            )}

            {activeProject && (
              <div className="mt-4 rounded-xl border border-slate-800 bg-[#0B0F19]/80 px-4 py-3 text-xs text-slate-300">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-cyan-300">{activeProject.repo_name}</span>
                  <span className="capitalize text-emerald-400">{activeProject.status}</span>
                </div>
                {activeProject.status_message && (
                  <p className="mt-1 text-slate-400">{activeProject.status_message}</p>
                )}
              </div>
            )}
          </div>
        </div>

        {/* 4-Step Pipeline Pills */}
        <div
          id="pipeline"
          className="mx-auto mt-6 flex max-w-2xl flex-wrap items-center justify-center gap-2.5"
        >
          {PIPELINE_STEPS.map((step, idx) => {
            const isDone = currentStepIdx > idx || (idx === 3 && currentStepIdx === 3);
            const isActive = currentStepIdx === idx && currentStepIdx < 3;
            return (
              <div
                key={step.key}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-medium transition-colors ${
                  isDone
                    ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                    : isActive
                      ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-300"
                      : "border-slate-800 bg-slate-900/70 text-slate-400"
                }`}
              >
                {isDone && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />}
                {isActive && <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-400" />}
                <span>{step.label}</span>
              </div>
            );
          })}
        </div>

        {/* 1-Click Sample Repos */}
        <section className="mt-14">
          <p className="mb-4 text-center text-xs font-semibold uppercase tracking-wider text-slate-400">
            1-Click Sample Repos (Instant Demo)
          </p>
          <div className="grid gap-4 md:grid-cols-3">
            {SAMPLE_REPOS.map((sample) => (
              <div
                key={sample.url}
                className="flex flex-col justify-between rounded-2xl border border-slate-800/90 bg-[#111827]/70 p-5 transition-colors hover:border-slate-700"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-white">{sample.title}</h3>
                    <span className="rounded-md border border-slate-700 bg-slate-800/80 px-2 py-0.5 text-[11px] text-slate-300">
                      {sample.language}
                    </span>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-slate-400">{sample.desc}</p>
                </div>

                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => {
                    setRepoUrl(sample.url);
                    launchDefense(sample.url);
                  }}
                  className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-400 transition-colors hover:text-emerald-300 disabled:opacity-50"
                >
                  <span>Launch Demo</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </section>
      </main>

      <GitHubRepoPickerModal
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        onSelectRepo={(url, autoStart) => {
          setRepoUrl(url);
          if (autoStart) {
            launchDefense(url);
          }
        }}
      />
    </div>
  );
}
