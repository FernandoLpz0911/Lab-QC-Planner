import { useState } from 'react'
import type { FormEvent } from 'react'
import { addFix } from './api'
import type { Control, Problem } from './api'

const FILTERS = ['open', 'closed', 'all'] as const
const LABELS = { open: 'Open', closed: 'Closed', all: 'All' }
const QUESTIONS = [
  { name: 'cause', label: 'What was wrong', length: 1000 },
  { name: 'action', label: 'What was done', length: 1000 },
  { name: 'initials', label: 'Initials', length: 10 },
] as const

const reading = ({ value, z }: Control) =>
  z === null ? `${value}` : `${value} (${z > 0 ? '+' : ''}${z} SD)`

function when({ first, last, runs }: Problem) {
  if (runs === 1) return first.measured_at
  return `${first.measured_at} to ${last}, ${runs} runs in a row`
}

export default function ProblemList({ test, analyzer, problems, rules, onSaved }: {
  test: string
  analyzer: string
  problems: Problem[]
  rules: Record<string, string>
  onSaved: () => void
}) {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>('open')
  const count = {
    open: problems.filter((p) => !p.fix).length,
    closed: problems.filter((p) => p.fix).length,
    all: problems.length,
  }
  const shown = problems
    .filter((p) => filter === 'all' || (filter === 'closed') === Boolean(p.fix))
    .reverse()

  return (
    <section id="problems">
      <h2>Problems</h2>
      <div className="tabs">
        {FILTERS.map((name) => (
          <button key={name} aria-pressed={filter === name} onClick={() => setFilter(name)}>
            {LABELS[name]} ({count[name]})
          </button>
        ))}
      </div>
      {shown.length === 0 && <p className="note">Nothing here.</p>}
      <ul className="problems">
        {shown.map((problem) => (
          <li key={problem.first.measured_at}>
            <h3>{when(problem)}</h3>
            <p>
              {problem.runs > 1 && 'First run: '}
              {problem.first.controls.map(reading).join(', ')}
            </p>
            {problem.rules.length === 0 ? (
              <p>It breaks none of the rules picked now.</p>
            ) : (
              <>
                {problem.rules.map((rule) => (
                  <p key={rule}>
                    {rule}: {rules[rule]}
                  </p>
                ))}
                <p>Looks like {problem.cause === 'random' ? 'a random error' : 'a shift or drift'}.</p>
              </>
            )}
            {problem.fix ? (
              <p>
                Wrong: {problem.fix.cause}
                <br />
                Done: {problem.fix.action}
                <br />
                <span className="note">
                  {problem.fix.initials}, {problem.fix.fixed_at}
                </span>
              </p>
            ) : (
              <FixForm test={test} analyzer={analyzer} run={problem.last} onSaved={onSaved} />
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function FixForm({ test, analyzer, run, onSaved }: {
  test: string
  analyzer: string
  run: string
  onSaved: () => void
}) {
  const [answers, setAnswers] = useState({ cause: '', action: '', initials: '' })
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function save(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    try {
      await addFix(test, { analyzer, measured_at: run, ...answers })
      onSaved()
    } catch (problem) {
      setError((problem as Error).message)
      setSaving(false)
    }
  }

  return (
    <details>
      <summary>Write down the fix</summary>
      <form onSubmit={(e) => void save(e)}>
        {QUESTIONS.map(({ name, label, length }) => (
          <label key={name}>
            {label}
            <input
              required
              maxLength={length}
              pattern=".*\S.*"
              title="This can't be blank"
              value={answers[name]}
              onChange={(e) => setAnswers({ ...answers, [name]: e.target.value })}
            />
          </label>
        ))}
        <p className="note">
          The rules start over after the run at {run}. A saved fix can't be changed.
        </p>
        {error && <p role="alert">{error}</p>}
        <button className="solid" disabled={saving}>
          Save and close
        </button>
      </form>
    </details>
  )
}
