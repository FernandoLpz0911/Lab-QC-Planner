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

export function uploadResults(file: File) {
  const body = new FormData()
  body.append('file', file)
  return request<{ rows: number; added: number }>('/results', { method: 'POST', body })
}
