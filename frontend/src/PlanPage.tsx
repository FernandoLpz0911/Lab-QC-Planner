import { useEffect, useState } from 'react'
import { getPlan, getPower, getAnalyzers } from './api'
import type { AnalyzerLevel, Level, Option, Plan, Power } from './api'
import PowerChart from './PowerChart'

const FIELDS = [
  { name: 'allowable', label: 'Allowable error (%)', step: '0.1' },
  { name: 'cv', label: 'CV (%)', step: '0.01' },
  { name: 'bias', label: 'Bias (%)', step: '0.1' },
  { name: 'patients', label: 'Patients between control runs', step: '1' },
] as const

const COMMON = { rules: '1-2s', controls: 2 }

const REASONS = {
  'false alarms': 'too many false alarms',
  shift: 'misses the shift too often',
  patients: 'too many patients per run',
}

const same = (a: { rules: string; controls: number }, b: typeof a) =>
  a.rules === b.rules && a.controls === b.controls
const title = (o: { rules: string; controls: number }) => `${o.rules}, ${o.controls} controls`
const percent = (value: number, digits = 0) => `${(value * 100).toFixed(digits)}%`

/** The level with the least room for error decides which rules the test needs. */
export function hardestLevel<T extends Level>(levels: T[]): T | undefined {
  const room = (l: Level) => (l.allowable ?? 0) / (l.cv ?? 1)
  return levels.filter((l) => l.allowable && l.cv).sort((a, b) => room(a) - room(b))[0]
}

/** What would have to change when nothing passes. */
function advice({ options, patients }: Plan): string {
  const longest = Math.max(
    0,
    ...options.filter((o) => o.fails.every((f) => f === 'patients')).map((o) => o.largest_run),
  )
  return longest > 0
    ? `It would work with a control run every ${longest} patients instead of ${patients}.`
    : 'Even with shorter runs, every option misses the shift or stops too many good runs. The test needs a smaller CV or bias.'
}

export default function PlanPage({ tests, test, onTest }: {
  tests: string[]
  test: string
  onTest: (test: string) => void
}) {
  const [inputs, setInputs] = useState<Record<string, string>>({
    allowable: '', cv: '', bias: '0', patients: '100',
  })
  const [from, setFrom] = useState<AnalyzerLevel>()
  const [plan, setPlan] = useState<Plan | null>(null)
  const [power, setPower] = useState<Power | null>(null)
  const [picked, setPicked] = useState<Option | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    getPower().then(setPower).catch((e: Error) => setError(e.message))
  }, [])

  useEffect(() => {
    if (!test) return
    let current = true
    getAnalyzers(test)
      .then((levels) => {
        if (!current) return
        const level = hardestLevel(levels)
        setFrom(level)
        setInputs((old) => ({
          ...old,
          allowable: level ? String(level.allowable) : '',
          cv: level ? String(level.cv) : '',
        }))
      })
      .catch((e: Error) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [test])

  useEffect(() => {
    if (FIELDS.some(({ name }) => !inputs[name])) {
      setPlan(null)
      return
    }
    let current = true
    getPlan(inputs)
      .then((next) => {
        if (!current) return
        setPlan(next)
        setPicked(null)
        setError('')
      })
      .catch((e: Error) => {
        if (!current) return
        setPlan(null)
        setError(e.message)
      })
    return () => {
      current = false
    }
  }, [inputs])

  const strongest = plan?.options.reduce((a, b) => (b.detection > a.detection ? b : a))
  const shown = picked ?? plan?.best ?? strongest
  const curves = (shown ? [shown, COMMON] : [])
    .filter((o, i, all) => all.findIndex((other) => same(o, other)) === i)
    .flatMap((o) => {
      const found = power?.options.find((p) => same(p, o))
      return found ? [{ name: title(o), rejects: found.rejects }] : []
    })

  return (
    <>
      <div className="controls">
        <label>
          Test
          <select value={test} onChange={(e) => onTest(e.target.value)}>
            {tests.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        {FIELDS.map(({ name, label, step }) => (
          <label key={name}>
            {label}
            <input
              type="number"
              step={step}
              value={inputs[name]}
              onChange={(e) => setInputs({ ...inputs, [name]: e.target.value })}
            />
          </label>
        ))}
      </div>
      {from && (
        <p className="note">
          Allowable error and CV start from level {from.level}
          {from.analyzer && ` on ${from.analyzer}`}, the hardest one. Bias has to come
          from proficiency testing or a peer group.
        </p>
      )}
      {error && <p role="alert">{error}</p>}

      {plan && (
        <>
          <p className="answer">
            {plan.best
              ? `Use ${plan.best.rules} with ${plan.best.controls} controls per run.`
              : 'No option here is good enough.'}
          </p>
          {!plan.best && <p>{advice(plan)}</p>}
          <p>
            This test has a sigma of {plan.sigma}. The rules must catch a shift of{' '}
            {plan.critical_shift} SD at least 90% of the time and reject at most 5% of good runs.
          </p>
          <p>
            Results can also spread out. The table shows how often each option notices when the SD
            grows {plan.critical_spread} times. That is harder to catch, so it is not required.
          </p>
          {power && <PowerChart shifts={power.shifts} curves={curves} critical={plan.critical_shift} />}
          <details>
            <summary>Compare all {plan.options.length} options</summary>
            <p className="note">
              Click a rule set to draw it. The chart compares it with 1-2s and 2 controls.
            </p>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Rules</th>
                    <th className="number">Controls</th>
                    <th className="number">False alarms</th>
                    <th className="number">Catches the shift</th>
                    <th className="number">Catches the spread</th>
                    <th className="number">Most patients per run</th>
                    <th>Good enough</th>
                  </tr>
                </thead>
                <tbody>
                  {plan.options.map((o) => (
                    <tr key={title(o)} className={shown && same(o, shown) ? 'picked' : ''}>
                      <td>
                        <button type="button" className="link" onClick={() => setPicked(o)}>
                          {o.rules}
                        </button>
                      </td>
                      <td className="number">{o.controls}</td>
                      <td className="number">{percent(o.false_rejects, 1)}</td>
                      <td className="number">{percent(o.detection)}</td>
                      <td className="number">{percent(o.spread_detection)}</td>
                      <td className="number">{o.largest_run >= 1000 ? '1000+' : o.largest_run}</td>
                      <td>{o.good_enough ? 'Yes' : `No, ${o.fails.map((f) => REASONS[f]).join(', ')}`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </>
  )
}
