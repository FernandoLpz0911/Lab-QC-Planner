import { useEffect, useState } from 'react'
import { getRuns, uploadResults } from './api'
import type { Review, TestList } from './api'
import Analyzers from './Analyzers'
import ControlChart from './ControlChart'
import ProblemList from './ProblemList'
import Targets from './Targets'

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

  const [picked, setPicked] = useState('')
  const names = list.analyzers[test] ?? []
  const analyzer = names.includes(picked) ? picked : (names[0] ?? '')
  const [saves, setSaves] = useState(0)
  const reload = () => setSaves((n) => n + 1)

  useEffect(() => {
    if (!test) return
    let current = true
    getRuns(test, analyzer, rules)
      .then((found) => {
        if (current) setReview(found)
      })
      .catch((error: Error) => current && setMessage(error.message))
    return () => {
      current = false
    }
  }, [test, analyzer, rules, list, saves])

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
    // Keep the order of the list, whatever order they were picked in.
    if (next.length > 0) setRules(Object.keys(list.rules).filter((r) => next.includes(r)))
  }

  const open = review?.problems.filter((p) => !p.fix).length ?? 0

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
        {names.length > 1 && (
          <label>
            Analyzer
            <select value={analyzer} onChange={(e) => setPicked(e.target.value)}>
              {names.map((name) => (
                <option key={name} value={name}>
                  {name || 'No name'}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="file">
          Add results
          <input
            type="file"
            accept=".csv"
            onChange={(e) => {
              void onFile(e.target.files?.[0])
              e.target.value = ''
            }}
          />
        </label>
        <a href="/api/example.csv">Example file</a>
      </div>
      {message && <p role="status">{message}</p>}
      {list.tests.length === 0 && (
        <p>There are no results yet. Add a CSV file, or look at the example file first.</p>
      )}

      {review && (
        <>
          <p className="answer">
            {open === 0
              ? 'Nothing needs attention.'
              : `${open} ${open === 1 ? 'problem needs' : 'problems need'} attention.`}
          </p>
          <p>
            {review.runs.filter((run) => run.broken.length > 0).length} of {review.runs.length} runs
            break a rule. {open > 0 && <a href="#problems">See them</a>}
          </p>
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

          <details>
            <summary>Rules: {rules.join(', ')}</summary>
            <div className="rules">
              {Object.entries(list.rules).map(([rule, meaning]) => (
                <label key={rule}>
                  <input
                    type="checkbox"
                    aria-label={rule}
                    checked={rules.includes(rule)}
                    onChange={() => toggle(rule)}
                  />
                  {rule} <span className="note">{meaning}</span>
                </label>
              ))}
            </div>
          </details>
          <Targets
            test={review.test}
            analyzer={review.analyzer}
            lots={review.lots}
            onSaved={reload}
          />

          <ProblemList
            key={`${review.test} ${review.analyzer}`}
            test={review.test}
            analyzer={review.analyzer}
            problems={review.problems}
            rules={list.rules}
            onSaved={reload}
          />
          {names.length > 1 && <Analyzers key={`compare ${test}`} test={test} list={list} />}
          <p>
            Download all tests: <a href="/api/problems.csv">problems and fixes</a>,{' '}
            <a href="/api/monthly.csv">monthly summary</a>
          </p>
        </>
      )}
    </>
  )
}
