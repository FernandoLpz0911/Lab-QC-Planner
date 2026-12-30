import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App'
import { hardestLevel } from './PlanPage'

const LIST = {
  tests: ['Glucose', 'Sodium'],
  analyzers: { Glucose: ['Main', 'Backup'], Sodium: [''] },
  rules: { '1-3s': 'One control is more than 3 SD from its mean', '10x': 'Ten in a row' },
  default_rules: ['1-3s', '10x'],
  demo: true,
}
const BAD_RUN = {
  measured_at: '2026-01-06 07:30',
  controls: [
    { level: 1, lot: 'A', value: 99, z: 4.1 },
    { level: 2, lot: 'B', value: 250, z: null },
  ],
  broken: [{ rule: '1-3s', levels: [1] }],
}
const lot = (level: number, name: string, mean: number | null) => ({
  level, lot: name, mean, sd: mean && 1, assigned: false, results: mean ? 20 : 3,
})
const REVIEW = {
  test: 'Glucose',
  analyzer: 'Main',
  rules: ['1-3s'],
  levels: [
    { level: 1, mean: 95, cv: 1, allowable: 8 },
    { level: 2, mean: 250, cv: 2, allowable: 8 },
  ],
  lots: [lot(1, 'A', 95), lot(2, 'B', null)],
  runs: [
    {
      measured_at: '2026-01-05 07:30',
      controls: [
        { level: 1, lot: 'A', value: 95, z: 0 },
        { level: 2, lot: 'A', value: 251, z: 0.2 },
      ],
      broken: [],
    },
    BAD_RUN,
  ],
  problems: [
    {
      first: { ...BAD_RUN, measured_at: '2026-01-02 07:30' },
      last: '2026-01-04 07:30', runs: 3, rules: ['10x'], cause: 'systematic',
      fix: { cause: 'Old reagent', action: 'New reagent', initials: 'AB', fixed_at: '2026-01-04 08:00' },
    },
    { first: BAD_RUN, last: BAD_RUN.measured_at, runs: 1, rules: ['1-3s'], cause: 'random', fix: null },
  ],
}
const onAnalyzer = (analyzer: string, level: number, cv: number, difference: number) => ({
  analyzer, level, cv, difference, mean: 95, allowable: 8, lot: 'A', lot_mean: 95,
})
const ANALYZERS = [
  onAnalyzer('Main', 1, 1, -0.7), onAnalyzer('Backup', 1, 1.4, 0.7),
  onAnalyzer('Main', 2, 1, -1), onAnalyzer('Backup', 2, 2, 1),
]
const option = (rules: string, controls: number, good_enough: boolean) => ({
  rules, controls, false_rejects: 0.01, detection: 0.9, spread_detection: 0.42, largest_run: 1000, good_enough,
  fails: good_enough ? [] : ['false alarms'],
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
let sent: { url: string; body: unknown }[]
let plan: { status: number; body: unknown }

beforeEach(() => {
  calls = []
  sent = []
  plan = { status: 200, body: PLAN }
  vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
    calls.push(url)
    if (typeof init?.body === 'string') sent.push({ url, body: JSON.parse(init.body) })
    const answer = (body: unknown, status = 200) =>
      Promise.resolve(new Response(JSON.stringify(body), { status }))
    if (url === '/api/tests') return answer(LIST)
    if (url.startsWith('/api/plan')) return answer(plan.body, plan.status)
    if (url.endsWith('/analyzers')) return answer(ANALYZERS)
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

test('an open problem says what broke and can be closed with a note', async () => {
  render(<App />)
  expect(await screen.findByText('1 problem needs attention.')).toBeTruthy()
  const problem = screen.getByText('2026-01-06 07:30').closest('li')!
  expect(within(problem).getByText(/1-3s: One control/)).toBeTruthy()
  expect(within(problem).getByText('99 (+4.1 SD), 250')).toBeTruthy()
  expect(within(problem).getByText('Looks like a random error.')).toBeTruthy()

  await userEvent.type(within(problem).getByLabelText('What was wrong'), 'Bubble')
  await userEvent.type(within(problem).getByLabelText('What was done'), 'Reran')
  await userEvent.type(within(problem).getByLabelText('Initials'), 'FL')
  await userEvent.click(within(problem).getByText('Save and close'))
  expect(sent).toEqual([
    {
      url: '/api/tests/Glucose/fixes',
      body: { analyzer: 'Main', measured_at: '2026-01-06 07:30', cause: 'Bubble', action: 'Reran', initials: 'FL' },
    },
  ])
  expect(calls.filter((c) => c.includes('/api/tests/Glucose/runs'))).toHaveLength(2)
})

test('closed problems show who fixed them', async () => {
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'Closed (1)' }))
  expect(screen.getByText('2026-01-02 07:30 to 2026-01-04 07:30, 3 runs in a row')).toBeTruthy()
  expect(screen.getByText('AB, 2026-01-04 08:00')).toBeTruthy()
  expect(screen.queryByText('Write down the fix')).toBeNull()
})

test('a lab can enter its own target', async () => {
  render(<App />)
  const form = await screen.findByRole('form', { name: 'Level 2, lot B', hidden: true })
  expect(within(form).getByText('3 of 20 results so far')).toBeTruthy()
  await userEvent.type(within(form).getByLabelText('Mean'), '250')
  await userEvent.type(within(form).getByLabelText('SD'), '2.5')
  await userEvent.click(within(form).getByText('Save'))
  expect(sent[0]).toEqual({
    url: '/api/tests/Glucose/targets',
    body: { analyzer: 'Main', level: 2, lot: 'B', mean: 250, sd: 2.5 },
  })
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
  await screen.findByText('1 problem needs attention.')
  await userEvent.click(screen.getByRole('checkbox', { name: '10x', hidden: true }))
  expect(calls.at(-1)).toBe('/api/tests/Glucose/runs?analyzer=Main&rules=1-3s')
  await userEvent.click(screen.getByRole('checkbox', { name: '1-3s', hidden: true }))
  expect((screen.getByRole('checkbox', { name: '1-3s', hidden: true }) as HTMLInputElement).checked).toBe(true)
})

test('two analyzers can be switched between and compared', async () => {
  render(<App />)
  expect(await screen.findByText(/Level 2, lot A: up to 2.0% apart. The allowable error is 8.0%/)).toBeTruthy()
  await userEvent.selectOptions(screen.getByLabelText('Analyzer'), 'Backup')
  expect(calls.at(-1)).toContain('/api/tests/Glucose/runs?analyzer=Backup')
  await userEvent.selectOptions(screen.getByLabelText('Test'), 'Sodium')
  expect(screen.queryByLabelText('Analyzer')).toBeNull()
  expect(calls.some((c) => c.startsWith('/api/tests/Sodium/runs?analyzer=&'))).toBe(true)
})

test('a bad file shows the line that is wrong', async () => {
  render(<App />)
  await screen.findByText('1 problem needs attention.')
  const file = new File(['x'], 'qc.csv', { type: 'text/csv' })
  await userEvent.upload(screen.getByLabelText(/Add results/), file)
  expect(await screen.findByText(/Line 3/)).toBeTruthy()
})

test('the plan starts from the harder level and names one option', async () => {
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'Choose rules' }))
  expect(await screen.findByText('Use 1-3s with 3 controls per run.')).toBeTruthy()
  expect(screen.getByText(/start from level 2 on Backup, the hardest one/)).toBeTruthy()
  expect(screen.getByText(/SD grows 2.42 times/)).toBeTruthy()
  expect(screen.getAllByText('42%')).toHaveLength(2)
  expect(screen.getByText('No, too many false alarms')).toBeTruthy()
  expect(calls.some((c) => c.includes('allowable=8&cv=2&bias=0&patients=100'))).toBe(true)
})

test('an impossible plan shows the reason and no old answer', async () => {
  plan = { status: 422, body: { detail: 'The bias alone uses up the allowable error.' } }
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'Choose rules' }))
  expect((await screen.findByRole('alert')).textContent).toMatch(/bias alone/)
  expect(screen.queryByText(/^Use /)).toBeNull()
})

test('when nothing passes, the page says what would', async () => {
  const long = { ...option('1-3s', 4, false), fails: ['patients'], largest_run: 55 }
  plan = { status: 200, body: { ...PLAN, best: null, options: [option('1-2s', 2, false), long] } }
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'Choose rules' }))
  expect(await screen.findByText(/a control run every 55 patients instead of 100/)).toBeTruthy()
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
