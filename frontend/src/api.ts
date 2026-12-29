export interface TestList {
  tests: string[]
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
  cause: string
}

export interface Level {
  level: number
  mean: number
  cv: number | null
  allowable: number | null
}

export interface Review {
  test: string
  rules: string[]
  levels: Level[]
  runs: Run[]
}

export interface Option {
  rules: string
  controls: number
  false_rejects: number
  detection: number
  spread_detection: number
  largest_run: number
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
  if (response.ok) return response.json()
  const body = await response.json().catch(() => null)
  throw new Error(
    typeof body?.detail === 'string' ? body.detail : 'The server could not answer. Try again.',
  )
}

export const getTests = () => request<TestList>('/tests')

export const getRuns = (test: string, rules: string[]) =>
  request<Review>(
    `/tests/${encodeURIComponent(test)}/runs?${new URLSearchParams({ rules: rules.join('/') })}`,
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
