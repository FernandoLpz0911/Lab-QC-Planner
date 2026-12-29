import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App'
import { hardestLevel } from './PlanPage'

const LIST = {
  tests: ['Glucose', 'Sodium'],
  rules: { '1-3s': 'One control is more than 3 SD from its mean', '10x': 'Ten in a row' },
  default_rules: ['1-3s', '10x'],
  demo: true,
}
const REVIEW = {
  test: 'Glucose',
  rules: ['1-3s'],
  levels: [
    { level: 1, mean: 95, cv: 1, allowable: 8 },
    { level: 2, mean: 250, cv: 2, allowable: 8 },
  ],
  runs: [
    {
      measured_at: '2026-01-05 07:30',
      controls: [
        { level: 1, lot: 'A', value: 95, z: 0 },
        { level: 2, lot: 'A', value: 251, z: 0.2 },
      ],
      broken: [],
      cause: '',
    },
    {
      measured_at: '2026-01-06 07:30',
      controls: [
        { level: 1, lot: 'A', value: 99, z: 4.1 },
        { level: 2, lot: 'B', value: 250, z: null },
      ],
      broken: [{ rule: '1-3s', levels: [1] }],
      cause: 'random',
    },
  ],
}
const option = (rules: string, controls: number, good_enough: boolean) => ({
  rules, controls, false_rejects: 0.01, detection: 0.9, spread_detection: 0.42, largest_run: 1000, good_enough,
})
const BEST = option('1-3s', 3, true)
const PLAN = {
  sigma: 4, critical_shift: 2.35, critical_spread: 2.42, patients: 100, best: BEST,
  options: [option('1-2s', 2, false), BEST],
}
const POWER = {
  shifts: [0, 3, 6],
  options: [
    { rules: '1-2s', controls: 2, rejects: [0.09, 0.9, 1] },
    { rules: '1-3s', controls: 3, rejects: [0.01, 0.8, 1] },
  ],
}

const average = (window: number, until_low: number | null) => ({
  window, cut: 0, low: 90, high: 110, false_alarms: 0.3, until_high: 12, until_low,
  good_enough: until_low !== null,
})
const WATCH = {
  results: 6000, mean: 100, error: 8, best: average(25, 30), options: [average(5, null), average(25, 30)],
}

let calls: string[]
let plan: { status: number; body: unknown }

beforeEach(() => {
  calls = []
  plan = { status: 200, body: PLAN }
  vi.stubGlobal('fetch', (url: string) => {
    calls.push(url)
    const answer = (body: unknown, status = 200) =>
      Promise.resolve(new Response(JSON.stringify(body), { status }))
    if (url === '/api/tests') return answer(LIST)
    if (url.startsWith('/api/plan')) return answer(plan.body, plan.status)
    if (url === '/api/power') return answer(POWER)
    if (url === '/api/results') return answer({ detail: 'Line 3: level and value must be numbers' }, 422)
    if (url.startsWith('/api/patients')) return answer(WATCH)
    return answer(REVIEW)
  })
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('lists the rejected run and what it broke', async () => {
  render(<App />)
  expect(await screen.findByText('1 of 2 runs rejected')).toBeTruthy()
  const row = screen.getByText('2026-01-06 07:30').closest('tr')!
  expect(within(row).getByText(/1-3s: One control/)).toBeTruthy()
  expect(within(row).getByText('99 (+4.1 SD), 250')).toBeTruthy()
  expect(within(row).getByText('Random error')).toBeTruthy()
})

test('the chart can be read with the arrow keys', async () => {
  render(<App />)
  const chart = await screen.findByRole('img', { name: /Level 1: 2 results, 1 part/ })
  chart.focus()
  await userEvent.keyboard('{ArrowLeft}')
  expect(screen.getByText(/Breaks 1-3s/)).toBeTruthy()
  await userEvent.keyboard('{ArrowLeft}')
  expect(screen.queryByText(/Breaks 1-3s/)).toBeNull()
})

test('turning a rule off asks for a new check, but one rule always stays on', async () => {
  render(<App />)
  await screen.findByText('1 of 2 runs rejected')
  await userEvent.click(screen.getByRole('checkbox', { name: '10x' }))
  expect(calls.at(-1)).toBe('/api/tests/Glucose/runs?rules=1-3s')
  await userEvent.click(screen.getByRole('checkbox', { name: '1-3s' }))
  expect((screen.getByRole('checkbox', { name: '1-3s' }) as HTMLInputElement).checked).toBe(true)
})

test('a bad file shows the line that is wrong', async () => {
  render(<App />)
  await screen.findByText('1 of 2 runs rejected')
  const file = new File(['x'], 'qc.csv', { type: 'text/csv' })
  await userEvent.upload(screen.getByLabelText(/Add results/), file)
  expect(await screen.findByText(/Line 3/)).toBeTruthy()
})

test('the plan starts from the harder level and names one option', async () => {
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'Choose rules' }))
  expect(await screen.findByText('Use 1-3s with 3 controls per run.')).toBeTruthy()
  expect(screen.getByText(/SD grows 2.42 times/)).toBeTruthy()
  expect(screen.getAllByText('42%')).toHaveLength(2)
  expect(calls.some((c) => c.includes('allowable=8&cv=2&bias=0&patients=100'))).toBe(true)
})

test('an impossible plan shows the reason and no old answer', async () => {
  plan = { status: 422, body: { detail: 'The bias alone uses up the allowable error.' } }
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'Choose rules' }))
  expect((await screen.findByRole('alert')).textContent).toMatch(/bias alone/)
  expect(screen.queryByText(/^Use /)).toBeNull()
})

test('patient averages use made-up results until a file is picked', async () => {
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'Patient averages' }))
  expect(await screen.findByText('Average the last 25 results.')).toBeTruthy()
  expect(screen.getByText(/at most 30 more results/)).toBeTruthy()
  expect(screen.getByText('Not noticed')).toBeTruthy()
  expect(calls).toContain('/api/patients?test=Glucose&error=8')
  await userEvent.upload(screen.getByLabelText(/Patient results/), new File(['value'], 'p.csv'))
  expect(await screen.findByText('Average the last 25 results.')).toBeTruthy()
  expect(calls.at(-1)).toBe('/api/patients?error=8')
})

test('the hardest level has the least allowable error per CV', () => {
  expect(hardestLevel(REVIEW.levels)?.level).toBe(2)
  expect(hardestLevel([{ level: 1, mean: 1, cv: null, allowable: 5 }])).toBeUndefined()
})
