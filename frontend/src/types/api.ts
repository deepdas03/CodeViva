export type VivaMode = "voice" | "text";
export type VivaDifficulty = "practice" | "strict";
export type VerdictType = "correct" | "partial" | "wrong";

export interface GitHubRepoSummary {
  name: string;
  full_name: string;
  html_url: string;
  description: string | null;
  language: string | null;
  stargazers_count: number;
  size_kb: number;
  default_branch: string;
  is_fork: boolean;
  is_private: boolean;
  updated_at: string;
}

export interface ProjectCreated {
  id: string;
  repo_url: string;
  repo_name: string;
  status: string;
  worker_mode: string;
}

export interface ProjectDetail {
  id: string;
  repo_url: string;
  repo_name: string;
  commit_sha: string | null;
  status: string;
  status_message: string | null;
  symbol_count: number;
  git_metrics: {
    commit_count?: number;
    unique_authors?: number;
    single_drop_ratio?: number;
    languages?: Record<string, number>;
  } | null;
  graph_summary: {
    node_count?: number;
    edge_count?: number;
  } | null;
}

export interface VivaTurnPayload {
  id: string;
  turn_index: number;
  parent_turn_id: string | null;
  probe_type: string;
  category: string;
  question_text: string;
  question_audio_path: string | null;
  file_path: string | null;
  symbol_name: string | null;
  line_range: [number, number] | null;
  source_code: string | null;
  call_graph_context?: {
    callers: string[];
    callees: string[];
  } | null;
}

export interface VivaSessionCreated {
  session_id: string;
  project_id: string;
  mode: VivaMode;
  difficulty: VivaDifficulty;
  state: string;
  pass_threshold: number;
  total_questions: number;
  stt_glossary: string[];
  current_turn: VivaTurnPayload;
}

export interface VivaSessionDetail {
  session_id: string;
  project_id: string;
  repo_name: string;
  mode: VivaMode;
  difficulty: VivaDifficulty;
  state: string;
  pass_threshold: number;
  total_questions: number;
  correctness_percentage: number | null;
  passed: boolean | null;
  stt_glossary: string[];
  current_turn: VivaTurnPayload | null;
}

export interface TurnEvaluation {
  verdict: VerdictType;
  turn_score: number;
  detected_vagueness: boolean;
  matched_points: string[];
  why_it_was_wrong: string[];
  ideal_solution: {
    summary: string;
    key_points_to_hit: string[];
    code_reference: string;
  };
  follow_up_needed: boolean;
  follow_up_question: string | null;
}

export interface AnswerSubmitResponse {
  completed: boolean;
  transcript: string;
  evaluation: TurnEvaluation;
  next_turn: VivaTurnPayload | null;
  report_url: string | null;
}

export interface TurnReviewItem {
  turn_id: string;
  turn_index: number;
  parent_turn_id: string | null;
  probe_type: string;
  category: string;
  file_path: string | null;
  symbol_name: string | null;
  line_range: [number, number] | null;
  source_code: string | null;
  question: string;
  user_answer_transcript: string | null;
  think_latency_ms: number | null;
  verdict: VerdictType;
  turn_score: number;
  why_it_was_wrong: string[];
  ideal_solution: {
    summary: string;
    key_points_to_hit: string[];
    code_reference: string;
  };
}

export interface SessionReport {
  session_id: string;
  project_id: string;
  repo_name: string;
  candidate_name: string | null;
  mode: VivaMode;
  difficulty: VivaDifficulty;
  state: string;
  pass_threshold: number;
  correctness_percentage: number;
  passed: boolean;
  category_scores: Record<string, number>;
  questions_correct: number;
  total_questions: number;
  wrong_or_partial_count: number;
  avg_think_latency_ms: number | null;
  turns_review: TurnReviewItem[];
}
