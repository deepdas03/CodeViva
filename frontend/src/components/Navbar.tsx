import { Activity, Github } from "lucide-react";
import { Link } from "react-router-dom";

export function Navbar() {
  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#0B0F19]/80 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-3.5">
        <Link to="/" className="flex items-center gap-2.5 group">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-emerald-500/30 bg-gradient-to-br from-emerald-500/20 to-cyan-500/20 shadow-inner">
            <Activity className="h-5 w-5 text-emerald-400 transition-transform group-hover:scale-110" />
          </div>
          <div>
            <span className="text-lg font-bold tracking-tight text-white">CodeViva</span>
            <span className="ml-2 hidden rounded-full border border-slate-700 bg-slate-900/90 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-cyan-400 sm:inline-block">
              Oral Defense AI
            </span>
          </div>
        </Link>

        <nav className="flex items-center gap-5 text-sm text-slate-400">
          <a href="#pipeline" className="hidden transition-colors hover:text-slate-100 sm:inline">
            How It Works
          </a>
          <a
            href="https://github.com"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-1.5 text-slate-300 transition-colors hover:border-slate-700 hover:text-white"
          >
            <Github className="h-4 w-4" />
            <span>GitHub</span>
          </a>
        </nav>
      </div>
    </header>
  );
}
