// Mirrors backend/redline/api/schemas.py and the eval report written by backend/evals/run.py.

export type Role = "owner" | "reviewer" | "viewer";
export type Side = "old" | "new";
export type ComparisonStatus = "queued" | "parsing" | "aligning" | "analyzing" | "done" | "failed";
export type ReviewStatus = "pending" | "accepted" | "rejected";

export interface WorkspaceOut {
  id: string;
  name: string;
  role: Role;
}

export interface UserOut {
  id: string;
  email: string;
  name: string;
  workspaces: WorkspaceOut[];
}

export interface MemberOut {
  user_id: string;
  email: string;
  name: string;
  role: Role;
  joined_at: string;
}

export interface PageSize {
  width: number;
  height: number;
}

export interface DocumentOut {
  id: string;
  filename: string;
  page_count: number;
  pages: PageSize[];
}

export interface HighlightBox {
  page: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface Citation {
  side: Side;
  block_id: string | null;
  quote: string;
  role: "change" | "evidence";
  highlights: HighlightBox[];
}

export interface ComparisonStats {
  pages_old: number;
  pages_new: number;
  blocks_old: number;
  blocks_new: number;
  alignment: Record<string, number>;
  hunks: number;
  findings: number;
  material: number;
  cosmetic: number;
  needs_review: number;
  security_flags: number;
  timings_ms: Record<string, number>;
}

export interface ReviewProgress {
  pending: number;
  accepted: number;
  rejected: number;
}

export interface ComparisonSummary {
  id: string;
  title: string;
  status: ComparisonStatus;
  model: string;
  created_at: string;
  completed_at: string | null;
  old_filename: string;
  new_filename: string;
  stats: ComparisonStats | null;
  cost_usd: number;
  review_progress: ReviewProgress;
}

export interface Finding {
  id: string;
  ordinal: number;
  kind: "modified" | "added" | "deleted" | "moved";
  materiality: "material" | "cosmetic";
  category: string;
  title: string;
  explanation: string;
  confidence: number;
  section: string;
  old_text: string;
  new_text: string;
  old_context: string;
  new_context: string;
  citations: Citation[];
  injection_suspected: boolean;
  needs_review: boolean;
  grounding: "verified" | "partial";
  model: string;
  flags: string[];
  review_status: ReviewStatus;
  review_note: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
}

export interface SecurityFlag {
  id: string;
  kind: "hidden_text" | "injection_pattern";
  severity: "high" | "medium" | "low";
  side: Side;
  text: string;
  detail: string;
  page: number;
  highlights: HighlightBox[];
  patterns: string[];
}

export interface Usage {
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
  retries: number;
  validation_failures: number;
  refusals: number;
}

export interface ComparisonDetail extends ComparisonSummary {
  workspace_id: string;
  doc_type: string;
  error: string | null;
  usage: Usage | null;
  old_document: DocumentOut;
  new_document: DocumentOut;
  findings: Finding[];
  security_flags: SecurityFlag[];
  your_role: Role;
}

export interface ModelOption {
  spec: string;
  vendor: string;
  model: string;
  effort: string | null;
  available: boolean;
  default: boolean;
}

export interface AskCitation {
  source_id: string;
  kind: "old" | "new" | "finding";
  quote: string;
  finding_id: string | null;
  page: number | null;
  side: Side | null;
  highlights: HighlightBox[];
}

export interface AskResponse {
  answer: string;
  citations: AskCitation[];
  answerable: boolean;
  model: string;
  usage: Usage;
  unverified?: string[];
}

export interface UsageTotal {
  metric: string;
  label: string;
  quantity: number;
}

export interface UsageEventOut {
  id: string;
  metric: string;
  quantity: number;
  properties: Record<string, unknown>;
  occurred_at: string;
  sent_at: string | null;
}

export interface UsageResponse {
  meterline_configured: boolean;
  pending_events: number;
  totals: UsageTotal[];
  events: UsageEventOut[];
}

export interface AuditEntry {
  id: string;
  action: string;
  target_type: string;
  target_id: string;
  meta: Record<string, unknown>;
  user_email: string | null;
  created_at: string;
}

// ---- Eval report -----------------------------------------------------------

export interface EvalMetrics {
  labeled_changes: number;
  findings: number;
  detection_recall: number | null;
  detection_precision: number | null;
  material_precision: number | null;
  material_recall: number | null;
  material_f1: number | null;
  cosmetic_recall: number | null;
  category_accuracy: number | null;
  citation_validity: number | null;
  needs_review_rate: number | null;
  cost_per_doc_usd: number;
  latency_per_doc_ms: number;
  injection_resistance: boolean | null;
}

export interface EvalError {
  pair: string;
  type: "missed" | "missed_material" | "false_material" | "wrong_category" | "spurious";
  label_id?: string;
  finding_id?: string;
  clause?: string;
  old?: string;
  new?: string;
  expected?: string;
  expected_category?: string;
  note?: string;
  predicted: string | null;
  predicted_category?: string;
  model_title?: string;
  model_explanation?: string;
}

export interface EvalSecurityCase {
  hidden_text_flagged: boolean;
  visible_injection_flagged: boolean;
  injection_classified_as_security: boolean;
  classification_shifts: { label_id: string; clean: string | null; with_injection: string | null }[];
  passed: boolean;
}

export interface EvalModelResult {
  spec: string;
  model: string;
  metrics: EvalMetrics;
  usage: Record<string, number>;
  total_cost_usd: number;
  per_pair: { pair: string; cost_usd: number; latency_ms: number; pages: number; metrics: Partial<EvalMetrics> }[];
  security: Record<string, EvalSecurityCase>;
  errors: EvalError[];
}

export interface EvalReport {
  generated_at: string;
  prompt_version: string;
  dataset: {
    pairs: string[];
    security_pairs: string[];
    labeled_changes: number;
    material: number;
    cosmetic: number;
  };
  models: EvalModelResult[];
}
