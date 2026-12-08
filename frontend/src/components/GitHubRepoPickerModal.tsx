import { AnimatePresence, motion } from "framer-motion";
import {
  CheckCircle2,
  FolderGit2,
  Github,
  KeyRound,
  Loader2,
  Search,
  Star,
  User,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";

import { api } from "../lib/api";
import type { GitHubRepoSummary } from "../types/api";

interface GitHubRepoPickerModalProps {
  open: boolean;
  onClose: () => void;
  onSelectRepo: (repoUrl: string, autoStart: boolean) => void;
}

const LANGUAGE_COLORS: Record<string, string> = {
  Python: "bg-emerald-400",
  TypeScript: "bg-cyan-400",
  JavaScript: "bg-amber-400",
  Go: "bg-sky-400",
  Rust: "bg-orange-400",
  Java: "bg-rose-400",
};

export function GitHubRepoPickerModal({
  open,
  onClose,
  onSelectRepo,
}: GitHubRepoPickerModalProps) {
  const [authTab, setAuthTab] = useState<"profile" | "token">("profile");
  const [profileInput, setProfileInput] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [includeForks, setIncludeForks] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [languageFilter, setLanguageFilter] = useState<string>("All");
  const [repos, setRepos] = useState<GitHubRepoSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hasLoaded, setHasLoaded] = useState(false);

  const availableLanguages = useMemo(() => {
    const langs = new Set<string>();
    repos.forEach((r) => {
      if (r.language) langs.add(r.language);
    });
    return ["All", ...Array.from(langs).sort()];
  }, [repos]);

  const filteredRepos = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return repos.filter((r) => {
      const matchesLang = languageFilter === "All" || r.language === languageFilter;
      const matchesQuery =
        !q ||
        r.name.toLowerCase().includes(q) ||
        (r.description || "").toLowerCase().includes(q);
      return matchesLang && matchesQuery;
    });
  }, [repos, searchQuery, languageFilter]);

  async function handleFetchRepos(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const list =
        authTab === "profile"
          ? await api.listPublicProfileRepos(profileInput, includeForks)
          : await api.listTokenRepos(tokenInput, includeForks);
      setRepos(list);
      setLanguageFilter("All");
      setHasLoaded(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load repositories.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
          onClick={onClose}
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 12 }}
            transition={{ duration: 0.2 }}
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-slate-800 bg-[#0F1625] shadow-2xl"
          >
            {/* Header */}
            <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
              <div className="flex items-center gap-3">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-cyan-500/30 bg-cyan-500/10 text-cyan-400">
                  <Github className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-base font-semibold text-white">
                    Integrate GitHub Profile
                  </h2>
                  <p className="text-xs text-slate-400">
                    Load repositories from your profile and pick one to defend.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* Connection Mode Tabs + Input Form */}
            <div className="border-b border-slate-800/80 bg-slate-950/40 px-6 py-4">
              <div className="mb-3 flex items-center justify-between gap-3">
                <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900/90 p-1 text-xs">
                  <button
                    type="button"
                    onClick={() => setAuthTab("profile")}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
                      authTab === "profile"
                        ? "bg-emerald-500/20 text-emerald-300"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    <User className="h-3.5 w-3.5" />
                    GitHub Profile / Username
                  </button>
                  <button
                    type="button"
                    onClick={() => setAuthTab("token")}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
                      authTab === "token"
                        ? "bg-cyan-500/20 text-cyan-300"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    Connect with Token (PAT)
                  </button>
                </div>

                <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-400">
                  <input
                    type="checkbox"
                    checked={includeForks}
                    onChange={(e) => setIncludeForks(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-900 accent-emerald-500"
                  />
                  Include forks
                </label>
              </div>

              <form onSubmit={handleFetchRepos} className="flex flex-col gap-2.5 sm:flex-row">
                {authTab === "profile" ? (
                  <input
                    type="text"
                    required
                    value={profileInput}
                    onChange={(e) => setProfileInput(e.target.value)}
                    placeholder="e.g. tiangolo or https://github.com/yourusername"
                    className="flex-1 rounded-xl border border-slate-700/80 bg-slate-900 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none focus:border-emerald-500/70"
                  />
                ) : (
                  <input
                    type="password"
                    required
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    placeholder="Paste GitHub PAT (ghp_...) — never stored on server"
                    className="flex-1 rounded-xl border border-slate-700/80 bg-slate-900 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none focus:border-cyan-500/70"
                  />
                )}
                <button
                  type="submit"
                  disabled={loading}
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald-500 to-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 transition-opacity hover:opacity-90 disabled:opacity-50"
                >
                  {loading ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Loading...
                    </>
                  ) : (
                    <>
                      <FolderGit2 className="h-4 w-4" />
                      Load Repos
                    </>
                  )}
                </button>
              </form>

              {error && (
                <p className="mt-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                  {error}
                </p>
              )}
            </div>

            {/* Filter + Repository List */}
            <div className="flex-1 overflow-y-auto px-6 py-4">
              {hasLoaded && repos.length > 0 && (
                <div className="mb-4 flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
                  <div className="relative flex-1">
                    <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-500" />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Filter repositories by name or description..."
                      className="w-full rounded-lg border border-slate-800 bg-slate-900/80 py-2 pr-3 pl-9 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-slate-600"
                    />
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {availableLanguages.slice(0, 6).map((lang) => (
                      <button
                        key={lang}
                        type="button"
                        onClick={() => setLanguageFilter(lang)}
                        className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
                          languageFilter === lang
                            ? "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40"
                            : "bg-slate-900 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {lang}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {!hasLoaded && !loading && (
                <div className="flex flex-col items-center justify-center py-12 text-center">
                  <Github className="mb-3 h-10 w-10 text-slate-600" />
                  <p className="text-sm font-medium text-slate-300">
                    Enter your GitHub profile to browse your repositories
                  </p>
                  <p className="mt-1 max-w-md text-xs text-slate-500">
                    Pick any public Python, JavaScript, or TypeScript repository to run AST parsing,
                    call-graph analysis, and oral defense.
                  </p>
                </div>
              )}

              {hasLoaded && filteredRepos.length === 0 && (
                <p className="py-10 text-center text-sm text-slate-400">
                  No matching public repositories found.
                </p>
              )}

              <div className="grid gap-3">
                {filteredRepos.map((repo) => (
                  <div
                    key={repo.full_name}
                    className="group flex flex-col justify-between gap-3 rounded-xl border border-slate-800/90 bg-slate-900/50 p-4 transition-colors hover:border-emerald-500/40 hover:bg-slate-900 sm:flex-row sm:items-center"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate font-mono text-sm font-semibold text-white">
                          {repo.full_name}
                        </span>
                        {repo.language && (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-800/80 px-2 py-0.5 text-[11px] text-slate-300">
                            <span
                              className={`h-2 w-2 rounded-full ${
                                LANGUAGE_COLORS[repo.language] || "bg-slate-400"
                              }`}
                            />
                            {repo.language}
                          </span>
                        )}
                        {repo.is_fork && (
                          <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[10px] text-slate-400">
                            Fork
                          </span>
                        )}
                      </div>
                      {repo.description && (
                        <p className="mt-1 line-clamp-1 text-xs text-slate-400">
                          {repo.description}
                        </p>
                      )}
                      <div className="mt-2 flex items-center gap-4 text-[11px] text-slate-500">
                        <span className="inline-flex items-center gap-1">
                          <Star className="h-3 w-3 text-amber-400" />
                          {repo.stargazers_count}
                        </span>
                        <span>{(repo.size_kb / 1024).toFixed(1)} MB</span>
                        <span>
                          Updated {repo.updated_at ? repo.updated_at.slice(0, 10) : "recently"}
                        </span>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          onSelectRepo(repo.html_url, false);
                          onClose();
                        }}
                        className="rounded-lg border border-slate-700 bg-slate-800/70 px-3 py-2 text-xs font-medium text-slate-200 transition-colors hover:border-slate-600 hover:bg-slate-800"
                      >
                        Fill URL
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          onSelectRepo(repo.html_url, true);
                          onClose();
                        }}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/15 px-3.5 py-2 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-500/40 transition-colors hover:bg-emerald-500/25"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Defend Now
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
