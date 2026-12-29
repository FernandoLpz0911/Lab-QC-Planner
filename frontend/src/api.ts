export interface TestList {
  tests: string[]
  analyzers: Record<string, string[]>
  rules: Record<string, string>
  default_rules: string[]
  demo: boolean
}

export interface Control {
  level: number
  lot: string
  value: number
  z: number | null
}

export interface Run {
  measured_at: string
  controls: Control[]
  broken: { rule: string; levels: number[] }[]
}

export interface Level {
  level: number
  mean: number
  cv: number | null
  allowable: number | null
}

/** One lot of control material and what it is judged against. */
export interface Lot {
  level: number
  lot: string
  mean: number | null
  sd: number | null
  assigned: boolean
  results: number
}

export interface Fix {
  cause: string
  action: string
  initials: string
  fixed_at: string
}

/** Bad runs in a row, up to the first good one or the run someone wrote a fix for. */
export interface Problem {
  first: Run
  last: string
  runs: number
  rules: string[]
  cause: string
  fix: Fix | null
}

/** One control level on one analyzer. The last three are null when there is nothing to compare. */
export interface AnalyzerLevel extends Level {
  analyzer: string
  lot: string | null
  lot_mean: number | null
  difference: number | null
}

export interface Review {
  test: string
  analyzer: string
  rules: string[]
  levels: Level[]
  lots: Lot[]
  runs: Run[]
  problems: Problem[]
}

export interface Option {
  rules: string
  controls: number
  false_rejects: number
  detection: number
  spread_detection: number
  largest_run: number
  fails: ('false alarms' | 'shift' | 'patients')[]
  good_enough: boolean
}

export interface Plan {
  sigma: number
  critical_shift: number
  critical_spread: number
  patients: number
  options: Option[]
  best: Option | null
}

export interface Power {
  shifts: number[]
  options: { rules: string; controls: number; rejects: number[] }[]
}

export interface Average {
  window: number
  cut: number
  low: number
  high: number
  false_alarms: number
  until_high: number | null
  until_low: number | null
  good_enough: boolean
}

export interface Watch {
  results: number
  mean: number
  error: number
  options: Average[]
  best: Average | null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init)
  if (response.status === 204) return undefined as T
  if (response.ok) return response.json()
  const body = await response.json().catch(() => null)
  throw new Error(
    typeof body?.detail === 'string' ? body.detail : 'The server could not answer. Try again.',
  )
}

export const getTests = () => request<TestList>('/tests')

export const getRuns = (test: string, analyzer: string, rules: string[]) =>
  request<Review>(
    `/tests/${encodeURIComponent(test)}/runs?${new URLSearchParams({ analyzer, rules: rules.join('/') })}`,
  )

export const getAnalyzers = (test: string) =>
  request<AnalyzerLevel[]>(`/tests/${encodeURIComponent(test)}/analyzers`)

const sendJson = (path: string, method: string, body: object) =>
  request<unknown>(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

export const addFix = (
  test: string,
  fix: Omit<Fix, 'fixed_at'> & { analyzer: string; measured_at: string },
) =>
  sendJson(`/tests/${encodeURIComponent(test)}/fixes`, 'POST', fix)

export const setTarget = (
  test: string,
  target: { analyzer: string; level: number; lot: string; mean: number; sd: number },
) => sendJson(`/tests/${encodeURIComponent(test)}/targets`, 'PUT', target)

export const clearTarget = (test: string, analyzer: string, { level, lot }: Lot) =>
  request<void>(
    `/tests/${encodeURIComponent(test)}/targets?${new URLSearchParams({ analyzer, level: String(level), lot })}`,
    { method: 'DELETE' },
  )

export const getPlan = (inputs: Record<string, string>) =>
  request<Plan>(`/plan?${new URLSearchParams(inputs)}`)

export const getPower = () => request<Power>('/power')

function post<T>(path: string, file: File) {
  const body = new FormData()
  body.append('file', file)
  return request<T>(path, { method: 'POST', body })
}

export const uploadResults = (file: File) => post<{ rows: number; added: number }>('/results', file)

/** With no file, the server uses made-up patient results for the test. */
export const getWatch = (test: string, error: string, file: File | null) =>
  file
    ? post<Watch>(`/patients?${new URLSearchParams({ error })}`, file)
    : request<Watch>(`/patients?${new URLSearchParams({ test, error })}`)
