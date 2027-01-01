// Typed helpers for the JSON API served by `carveout ui` (src/carveout/ui/app.py).
// Everything is read-only apart from running checks and Lean certificates.

export type Verdict = 'compliant' | 'violation' | 'escalate' | 'not_applicable'
export type Tri = 'yes' | 'no' | 'unknown'
export type Facts = Record<string, unknown>

export interface PackSummary {
  id: string
  title: string
  version: string
  jurisdictions: string[]
  rules: number
  scenarios: number
  statuses: string[]
  delegates: string[]
  delegated_by: string[]
  sources: string[]
  error?: string
}

export interface Meta {
  version: string
  caveat: string
  packs: PackSummary[]
  lean: { available: boolean; how_to_enable: string[] }
  verdicts: Record<Verdict, string>
}

export interface TourStep {
  id: string
  title: string
  pack: string
  expect: Verdict
  story: string
  why: string
  require_approved: boolean
  capability: string
  changes: { set: Facts; drop: string[] }
  facts: Facts
}

export interface FactSpec {
  type: 'bool' | 'enum' | 'int'
  values?: string[]
  doc?: string
  cites?: string[]
  handles?: string[]
}

export interface CiteRef {
  id: string
  source: string
  resolved: boolean
}

export interface RuleRow {
  id: string
  title: string
  status: string
  effective_status: string
  cites: CiteRef[]
  exceptions: { encoded: number; marked: number; excluded: number }
  delegates_to: string[]
}

export interface Scenario {
  name: string
  description: string | null
  require_approved: boolean
  expect: Verdict
  facts: Facts
}

export interface PackDetail extends PackSummary {
  // (delegated_by is filled in from /api/meta by PackView)
  description: string | null
  facts: Record<string, FactSpec>
  scope: string | null
  rules_detail: RuleRow[]
  scenarios_detail: Scenario[]
}

export interface Marker {
  ref: string
  kind: string
  text: string
}

export interface Provision {
  id: string
  resolved: boolean
  source: string
  doc?: string
  heading?: string
  kind?: string
  text?: string | null
  sha256?: string
  source_url?: string | null
  as_of?: string
  licence?: string
  paraphrase?: boolean
  markers?: Marker[]
}

export interface MarkerHandling {
  rule: string
  marker: string
  kind: string
  text: string
  handled_by: string | null
  status: string | null
}

export interface RuleException {
  id: string
  status: 'encoded' | 'marked' | 'excluded'
  shared: string | null
  handles: string[]
  cites: Provision[]
  when: string | null
  reason: string | null
}

export interface RuleDetail {
  pack: string
  rule: string
  title: string
  file: string | null
  status: string
  effective_status: string
  notes: string | null
  cites: Provision[]
  applies: string
  violated: string
  exceptions: RuleException[]
  facts: Record<string, FactSpec | null>
  semantics: string
  markers: MarkerHandling[]
}

export interface LintIssue {
  code: string
  severity: 'error' | 'warning'
  file: string | null
  rule_id: string | null
  message: string
}

export interface ReportException {
  rule: string
  id: string
  shared: string | null
  handles: string[]
  cites: string[]
  when: string | null
  reason: string | null
}

export interface Report {
  pack: string
  version: string
  title: string
  pack_digest: string
  corpus: { docs: Record<string, string>; missing_docs: string[]; licences: string[] }
  rules: {
    total: number
    by_status: Record<string, string[]>
    by_effective_status: Record<string, string[]>
  }
  exceptions: Record<'encoded' | 'marked' | 'excluded', ReportException[]>
  markers: MarkerHandling[]
  unhandled_markers: MarkerHandling[]
  scenarios: { total: number; failing: number; run: boolean } | null
  lint: LintIssue[]
  delegates: Record<string, { version: string } | null>
}

export interface Finding {
  rule: string
  kind: 'violation' | 'escalate'
  cites: { id: string; sha256: string | null }[]
  unknown_facts: string[]
  marked_exceptions: string[]
  escalated_packs: string[]
  rule_status: string
}

export interface SubDecision {
  pack: string
  pack_version: string
  pack_digest: string
  verdict: Verdict
  decision_id: string
}

export interface DecisionRecord {
  pack: string
  pack_version: string
  pack_digest: string
  rule_ids_evaluated: string[]
  inputs: Facts
  require_approved: boolean
  scope: Tri
  scope_unknown_facts: string[]
  verdict: Verdict
  findings: Finding[]
  unapproved_rules: string[]
  reasons: string[]
  sub_decisions: Record<string, SubDecision>
  engine_version: string
  decided_at: string
  decision_id: string
}

export interface TraceRow {
  rule: string
  title: string
  status: string
  applies: Tri
  violated: Tri
  exceptions: { id: string; status: string; value: Tri }[]
  defeated: Tri
  fires: Tri
  applies_expr: string
  violated_expr: string
}

export interface CheckResult {
  record: DecisionRecord
  trace: TraceRow[]
  scope_expr: string | null
  provisions: Record<string, Provision>
  rule_titles: Record<string, string>
  command: string
}

export interface CertResult {
  passed: boolean
  wall_s: number
  build_s: number
  cert_file: string
  cert_sha256: string
  expected: Record<string, unknown>
  output: string
  decision_id: string
  command: string
  certificate_source: string | null
  sub_certificates: Record<string, { passed: boolean; cert_file: string; cert_sha256: string }> | null
}

export interface Job {
  id: string
  pack: string
  state: 'queued' | 'building' | 'checking' | 'done' | 'error'
  stage: string
  elapsed_s: number
  result: CertResult | null
  error: string | null
}

export interface McpInfo {
  tools: {
    name: string
    title: string | null
    description: string
    input_schema: Record<string, unknown>
    annotations: Record<string, boolean> | null
  }[]
  instructions: string
  example: { tool: string; arguments: Record<string, unknown>; arguments_note: string; result: unknown }
  setup: { claude_code: string; json: unknown }
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public body: Record<string, unknown> = {},
  ) {
    super(message)
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    body = null
  }
  if (!res.ok) {
    const b = (body ?? {}) as Record<string, unknown>
    throw new ApiError(String(b.error ?? `${res.status} ${res.statusText}`), res.status, b)
  }
  return body as T
}

function post<T>(url: string, data: unknown): Promise<T> {
  return request<T>(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
}

const enc = encodeURIComponent

export interface CheckInput {
  pack: string
  facts?: Facts
  facts_text?: string
  require_approved: boolean
}

export const api = {
  meta: () => request<Meta>('/api/meta'),
  tour: () => request<TourStep[]>('/api/tour'),
  pack: (id: string) => request<PackDetail>(`/api/packs/${enc(id)}`),
  rule: (id: string, rule: string) => request<RuleDetail>(`/api/packs/${enc(id)}/rules/${enc(rule)}`),
  report: (id: string) => request<Report>(`/api/packs/${enc(id)}/report`),
  mcp: () => request<McpInfo>('/api/mcp'),
  check: (input: CheckInput) => post<CheckResult>('/api/check', input),
  certify: (input: CheckInput) => post<Job>('/api/certify', input),
  job: (id: string) => request<Job>(`/api/jobs/${enc(id)}`),
}

// Cached once per page load: the packs are read-only while the server runs.
let metaPromise: Promise<Meta> | null = null
export function getMeta(): Promise<Meta> {
  metaPromise ??= api.meta()
  return metaPromise
}
let tourPromise: Promise<TourStep[]> | null = null
export function getTour(): Promise<TourStep[]> {
  tourPromise ??= api.tour()
  return tourPromise
}
const packCache = new Map<string, Promise<PackDetail>>()
export function getPack(id: string): Promise<PackDetail> {
  if (!packCache.has(id)) packCache.set(id, api.pack(id))
  return packCache.get(id)!
}

export const EXIT_CODES: Record<Verdict, number> = {
  compliant: 0,
  violation: 3,
  escalate: 4,
  not_applicable: 5,
}

/** Facts as YAML-ish text a person can edit (JSON is valid YAML, so we emit one fact per line). */
export function factsToText(facts: Facts): string {
  return Object.entries(facts)
    .map(([k, v]) => `${k}: ${JSON.stringify(v)}`)
    .join('\n')
}
