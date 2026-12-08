import type {
  AnswerSubmitResponse,
  GitHubRepoSummary,
  ProjectCreated,
  ProjectDetail,
  SessionReport,
  VivaDifficulty,
  VivaMode,
  VivaSessionCreated,
  VivaSessionDetail,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");

export function resolveApiUrl(path: string): string {
  if (!path) return "";
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_BASE}${path}`;
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(resolveApiUrl(url), init);
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const errBody = await resp.json();
      if (errBody?.detail) {
        message = typeof errBody.detail === "string" ? errBody.detail : JSON.stringify(errBody.detail);
      }
    } catch {
      // keep fallback message
    }
    throw new Error(message);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  listPublicProfileRepos(profile: string, includeForks = false): Promise<GitHubRepoSummary[]> {
    const params = new URLSearchParams({
      profile,
      include_forks: String(includeForks),
    });
    return apiFetch(`/api/github/repos?${params.toString()}`);
  },

  listTokenRepos(githubToken: string, includeForks = false): Promise<GitHubRepoSummary[]> {
    return apiFetch("/api/github/my-repos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ github_token: githubToken, include_forks: includeForks }),
    });
  },

  submitProject(repoUrl: string): Promise<ProjectCreated> {
    return apiFetch("/api/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_url: repoUrl }),
    });
  },

  getProject(projectId: string): Promise<ProjectDetail> {
    return apiFetch(`/api/projects/${projectId}`);
  },

  startSession(payload: {
    project_id: string;
    mode: VivaMode;
    difficulty: VivaDifficulty;
    num_questions: number;
    candidate_name?: string;
  }): Promise<VivaSessionCreated> {
    return apiFetch("/api/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  getSession(sessionId: string): Promise<VivaSessionDetail> {
    return apiFetch(`/api/sessions/${sessionId}`);
  },

  submitTextAnswer(
    sessionId: string,
    transcript: string,
    thinkLatencyMs?: number,
  ): Promise<AnswerSubmitResponse> {
    return apiFetch(`/api/sessions/${sessionId}/answer`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        answer_transcript: transcript,
        think_latency_ms: thinkLatencyMs,
      }),
    });
  },

  submitAudioAnswer(
    sessionId: string,
    audioBlob: Blob,
    thinkLatencyMs?: number,
  ): Promise<AnswerSubmitResponse> {
    const form = new FormData();
    form.append("audio", audioBlob, "answer.webm");
    if (thinkLatencyMs !== undefined) {
      form.append("think_latency_ms", String(thinkLatencyMs));
    }
    return apiFetch(`/api/sessions/${sessionId}/answer-audio`, {
      method: "POST",
      body: form,
    });
  },

  retryTurn(
    sessionId: string,
    turnId: string,
    transcript: string,
  ): Promise<{
    turn_id: string;
    evaluation: AnswerSubmitResponse["evaluation"];
    correctness_percentage: number | null;
    passed: boolean | null;
  }> {
    return apiFetch(`/api/sessions/${sessionId}/turns/${turnId}/retry`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answer_transcript: transcript }),
    });
  },

  getReport(sessionId: string): Promise<SessionReport> {
    return apiFetch(`/api/sessions/${sessionId}/report`);
  },

  healthCheck(): Promise<{ status: string }> {
    return apiFetch("/health");
  },
};
