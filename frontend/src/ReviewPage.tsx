import { useEffect, useState } from 'react'
import { getRuns, uploadResults } from './api'
import type { Review, TestList } from './api'
import ControlChart from './ControlChart'

interface Props {
  list: TestList
  test: string
  onTest: (test: string) => void
  onUploaded: () => void
}

export default function ReviewPage({ list, test, onTest, onUploaded }: Props) {
  const [rules, setRules] = useState(list.default_rules)
  const [review, setReview] = useState<Review | null>(null)
  const [message, setMessage] = useState('')

  useEffect(() => {
    if (!test) return
    let current = true
    getRuns(test, rules)
      .then((found) => current && setReview(found))
      .catch((error: Error) => current && setMessage(error.message))
    return () => {
      current = false
    }
  }, [test, rules, list])

  async function onFile(file: File | undefined) {
    if (!file) return
    try {
      const { rows, added } = await uploadResults(file)
      setMessage(`${added} new results from ${rows} rows.`)
      onUploaded()
    } catch (error) {
      setMessage((error as Error).message)
    }
  }

  function toggle(rule: string) {
    const next = rules.includes(rule) ? rules.filter((r) => r !== rule) : [...rules, rule]
    if (next.length > 0) setRules(next)
  }

  const rejected = review?.runs.filter((run) => run.broken.length > 0) ?? []

  return (
    <>
      <div className="controls">
        <label>
          Test
          <select value={test} onChange={(e) => onTest(e.target.value)}>
            {list.tests.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label>
          Add results (CSV)
          <input
            type="file"
            accept=".csv"
            onChange={(e) => {
              void onFile(e.target.files?.[0])
              e.target.value = ''
            }}
          />
        </label>
        <a href="/api/monthly.csv">Download monthly summary</a>
      </div>
      {message && <p role="status">{message}</p>}
      <fieldset>
        <legend>Rules</legend>
        {Object.entries(list.rules).map(([rule, meaning]) => (
          <label key={rule} title={meaning}>
            <input type="checkbox" checked={rules.includes(rule)} onChange={() => toggle(rule)} />
            {rule}
          </label>
        ))}
      </fieldset>

      {review && (
        <>
          {review.levels.map(({ level, mean, cv }) => (
            <section key={level}>
              <h2>
                Level {level}
                <small>
                  {' '}
                  mean {mean}
                  {cv !== null && `, CV ${cv}%`}
                </small>
              </h2>
              <ControlChart runs={review.runs} level={level} />
            </section>
          ))}
          <p className="note">
            <span className="diamond" /> breaks a rule. Point at a chart, or use the arrow keys, to
            read each result.
          </p>

          <h2>
            {rejected.length} of {review.runs.length} runs rejected
          </h2>
          {rejected.length > 0 && (
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Results</th>
                    <th>Broken rules</th>
                    <th>Likely cause</th>
                  </tr>
                </thead>
                <tbody>
                  {rejected.map((run) => (
                    <tr key={run.measured_at}>
                      <td>{run.measured_at}</td>
                      <td>
                        {run.controls
                          .map((c) =>
                            c.z === null ? c.value : `${c.value} (${c.z > 0 ? '+' : ''}${c.z} SD)`,
                          )
                          .join(', ')}
                      </td>
                      <td>
                        {run.broken.map((b) => (
                          <div key={b.rule}>
                            {b.rule}: {list.rules[b.rule]}
                          </div>
                        ))}
                      </td>
                      <td>{run.cause === 'random' ? 'Random error' : 'Shift or drift'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  )
}
