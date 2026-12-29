import { useEffect, useState } from 'react'
import { getRuns, getWatch } from './api'
import type { Watch } from './api'
import { hardestLevel } from './PlanPage'

const results = (count: number | null) => (count === null ? 'Not noticed' : count)

export default function PatientsPage({ tests, test, onTest, demo }: {
  tests: string[]
  test: string
  onTest: (test: string) => void
  demo: boolean
}) {
  const [allowable, setAllowable] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [watch, setWatch] = useState<Watch | null>(null)
  const [problem, setProblem] = useState('')

  useEffect(() => {
    if (!test) return
    let current = true
    getRuns(test, ['1-3s'])
      .then(({ levels }) => {
        if (current) setAllowable(String(hardestLevel(levels)?.allowable ?? ''))
      })
      .catch((e: Error) => current && setProblem(e.message))
    return () => {
      current = false
    }
  }, [test])

  useEffect(() => {
    setWatch(null)
    setProblem('')
    if (!allowable || (!file && !demo)) return
    let current = true
    getWatch(test, allowable, file)
      .then((found) => current && setWatch(found))
      .catch((e: Error) => current && setProblem(e.message))
    return () => {
      current = false
    }
  }, [test, allowable, file, demo])

  const best = watch?.best
  return (
    <>
      <p>
        Controls are only measured a few times a day. When a machine drifts, the average of the
        patient results moves too, and it can be watched all day.
      </p>
      <div className="controls">
        <label>
          Test
          <select
            value={test}
            onChange={(e) => {
              setFile(null)
              onTest(e.target.value)
            }}
          >
            {tests.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label>
          Error to notice (%)
          <input
            type="number"
            step="0.1"
            value={allowable}
            onChange={(e) => setAllowable(e.target.value)}
          />
        </label>
        <label>
          Patient results (CSV)
          <input
            key={test}
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </label>
      </div>
      <p className="note">
        The file needs a value column with one test, oldest result first. Only that column is read
        and nothing is saved.
      </p>
      {problem && <p role="alert">{problem}</p>}

      {watch && (
        <>
          <p className="answer">
            {best
              ? `Average the last ${best.window} results.`
              : 'No average is good enough for this test.'}
          </p>
          <p>
            {best
              ? `When results are ${watch.error}% off, half of the time it takes at most ${Math.max(best.until_high ?? 0, best.until_low ?? 0)} more results to notice.`
              : `Each one either gives more than 1 false alarm per 1,000 results or misses a ${watch.error}% error too often.`}{' '}
            This was tried on {watch.results.toLocaleString('en-US')} {file ? '' : 'made-up '}
            results: the limits come from the first half, the numbers from the second.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th className="number">Results averaged</th>
                  <th className="number">Left out at each end</th>
                  <th className="number">Limits</th>
                  <th className="number">False alarms per 1,000</th>
                  <th className="number">Until too high is noticed</th>
                  <th className="number">Until too low is noticed</th>
                  <th>Good enough</th>
                </tr>
              </thead>
              <tbody>
                {watch.options.map((o) => (
                  <tr
                    key={`${o.window} ${o.cut}`}
                    className={best?.window === o.window && best.cut === o.cut ? 'picked' : ''}
                  >
                    <td className="number">{o.window}</td>
                    <td className="number">{Math.round(o.cut * 100)}%</td>
                    <td className="number nowrap">
                      {o.low} to {o.high}
                    </td>
                    <td className="number">{o.false_alarms.toFixed(1)}</td>
                    <td className="number">{results(o.until_high)}</td>
                    <td className="number">{results(o.until_low)}</td>
                    <td>{o.good_enough ? 'Yes' : 'No'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  )
}
