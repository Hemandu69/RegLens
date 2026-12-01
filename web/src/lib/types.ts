export type BusinessType = "bank" | "digital_lender" | "payment_aggregator" | "ppi_issuer";
export type Topic = "kyc" | "digital_lending" | "payment_aggregators" | "ppi" | "conduct" | "outsourcing" | "fraud";

export const BUSINESS_TYPES: { value: BusinessType; label: string }[] = [
  { value: "bank", label: "Bank" },
  { value: "digital_lender", label: "NBFC or digital lender" },
  { value: "payment_aggregator", label: "Payment aggregator" },
  { value: "ppi_issuer", label: "Wallet (PPI) issuer" },
];

export type Source = {
  label: string;
  paragraph_id: number;
  document_id: number;
  para_no: string;
  heading_path: string | null;
  text: string;
  document_title: string;
  document_url: string;
  ref_no: string | null;
  effective_from: string;
  effective_to: string | null;
  has_newer_version: boolean;
};

export type AskResult = {
  answer_id: number | null;
  share_key?: string | null;
  status: "answered" | "not_covered" | "unsupported" | "unavailable";
  question: string;
  as_of: string;
  claims: { text: string; sources: string[] }[];
  missing: string;
  sources: Source[];
  warnings: string[];
  reason: string | null;
  cached: boolean;
  provider: string | null;
  model: string | null;
  data_notice: string | null;
  timings_ms: Record<string, number>;
  disclaimer: string;
};

export type DocumentSummary = {
  id: number;
  title: string;
  ref_no: string | null;
  doc_type: string;
  issued_on: string | null;
  withdrawn_on?: string | null;
  topics: string[];
  applies_to: string[];
  applies_to_confirmed: boolean;
  url: string;
  paragraphs: number;
  amendments_approved: number;
  amendments_pending: number;
};

export type Paragraph = {
  id: number;
  para_no: string;
  heading_path: string | null;
  text: string;
  is_table: boolean;
  table_data: string[][] | null;
  effective_from: string;
  effective_to: string | null;
  footnotes: { marker: string; text: string; links: string[]; date: string | null }[];
  versions: number;
};

export type DocumentOut = { document: DocumentSummary; as_of: string; paragraphs: Paragraph[] };

export type History = {
  document_id: number;
  para_no: string;
  versions: { id: number; text: string; effective_from: string; effective_to: string | null }[];
  changes: {
    action: string;
    effective_from: string | null;
    status: string;
    origin: string;
    source: string | null;
    source_url: string | null;
    has_old_text: boolean;
  }[];
  gap: boolean;
};

export type Membership = { org_id: string; name: string; slug: string; role: string };
export type Me = {
  user_id: string;
  email: string;
  name: string | null;
  digest: boolean;
  signin_emails: boolean;
  is_admin: boolean;
  organisations: Membership[];
};
export type Org = {
  org_id: string;
  name: string;
  slug: string;
  business_types: string[];
  role: string;
  invite_code: string | null;
  members: { user_id: string; email: string; name: string | null; role: string }[];
};
export type HistoryItem = {
  question_id: number;
  asked_at: string;
  query: string;
  as_of: string;
  business_type: string | null;
  status: string | null;
  claims: number;
  provider: string | null;
};

export type TrackerStatus = "todo" | "in_progress" | "done" | "not_applicable";
export const TRACKER_STATUSES: { value: TrackerStatus; label: string }[] = [
  { value: "todo", label: "To do" },
  { value: "in_progress", label: "In progress" },
  { value: "done", label: "Done" },
  { value: "not_applicable", label: "Not applicable" },
];
export type TrackerItem = {
  obligation_id: number;
  document_id: number;
  document_title: string;
  ref_no: string | null;
  para_no: string;
  paragraph_id: number;
  chapter: string | null;
  actor: string;
  action: string;
  deadline_text: string | null;
  deadline_date: string | null;
  applies_to: BusinessType[];
  paragraph_changed: boolean;
  current_paragraph_id: number | null;
  status: TrackerStatus;
  owner_user_id: string | null;
  owner_name: string | null;
  notes: string | null;
  due_date?: string | null;
  recurrence?: string | null;
  updated_at: string | null;
};
export type Tracker = {
  org_id: string;
  business_types: BusinessType[];
  counts: Record<TrackerStatus, number>;
  items: TrackerItem[];
};
export type TrackerPatch = { status?: TrackerStatus; owner_user_id?: string | null; notes?: string; due_date?: string | null };

export type ReviewSummary = {
  obligations: number;
  amendments: number;
  documents_unconfirmed: number;
  obligations_by_document: { document_id: number; title: string; pending: number }[];
};
export type ReviewObligation = {
  id: number;
  actor: string;
  action: string;
  deadline_text: string | null;
  deadline_date: string | null;
  applies_to: string[];
  extracted_by: string;
  status: string;
  review_note: string | null;
  document_id: number;
  document_title: string;
  paragraph_id: number;
  para_no: string;
  chapter: string | null;
  paragraph_text: string;
};
export type ReviewObligations = { total: number; items: ReviewObligation[] };
export type ReviewAmendment = {
  id: number;
  origin: string;
  action: string;
  status: string;
  effective_from: string | null;
  target_document_id: number | null;
  target_document_title: string | null;
  target_para_no: string | null;
  source: string | null;
  source_url: string | null;
  evidence: string | null;
  new_text: string | null;
  old_text: string | null;
  current_text: string | null;
  confidence: number | null;
  extracted_by: string;
  review_note: string | null;
};
export type ReviewDocument = {
  id: number;
  title: string;
  ref_no: string | null;
  doc_type: string;
  issued_on: string | null;
  url: string;
  topics: string[];
  applies_to: string[];
  applies_to_confirmed: boolean;
};

/** A public snapshot of one answer (GET /shared/{token}). */
export type SharedAnswer = {
  token: string;
  question: string;
  as_of: string;
  business_type: string | null;
  claims: { text: string; sources: string[] }[];
  missing: string;
  sources: Omit<Source, "has_newer_version">[];
  answered_at: string;
  created_at: string;
};

/** Something the signed-in person follows (GET /me/watches). para_no "" = a whole document. */
export type Watch = {
  id: number;
  document_id: number;
  document_title: string;
  ref_no: string | null;
  para_no: string;
  paragraph_id: number | null;
  text: string | null;
  last_changed: string | null;
  withdrawn_on: string | null;
};

/** GET /admin/review/progress: one direction's review progress. */
export type ReviewProgress = {
  document_id: number;
  title: string;
  approved: number;
  rejected: number;
  pending: number;
  total: number;
  chapters: { chapter: string; pending: number }[];
};
