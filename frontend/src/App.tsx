import { useCallback, useEffect, useState } from 'react'
import { getTests } from './api'
import type { TestList } from './api'
import PatientsPage from './PatientsPage'
import PlanPage from './PlanPage'
import ReviewPage from './ReviewPage'

export default function App() {
  const [list, setList] = useState<TestList | null>(null)
  const [test, setTest] = useState('')
  const [page, setPage] = useState<'review' | 'plan' | 'patients'>('review')
  const [error, setError] = useState('')

  const load = useCallback(() => {
    getTests()
      .then((found) => {
        setList(found)
        setTest((old) => old || (found.tests[0] ?? ''))
      })
      .catch((e: Error) => setError(e.message))
  }, [])
  useEffect(load, [load])

  return (
    <main>
      <header>
        <h1>Lab QC Planner</h1>
        <nav>
          <button aria-pressed={page === 'review'} onClick={() => setPage('review')}>
            Check results
          </button>
          <button aria-pressed={page === 'plan'} onClick={() => setPage('plan')}>
            Choose rules
          </button>
          <button aria-pressed={page === 'patients'} onClick={() => setPage('patients')}>
            Patient averages
          </button>
        </nav>
      </header>
      {error && <p role="alert">{error}</p>}
      {list?.demo && (
        <p className="note">
          These are made-up results with a few problems added on purpose. Anything you add is gone
          when the app stops.
        </p>
      )}
      {list && page === 'review' && (
        <ReviewPage list={list} test={test} onTest={setTest} onUploaded={load} />
      )}
      {list && page === 'plan' && <PlanPage tests={list.tests} test={test} onTest={setTest} />}
      {list && page === 'patients' && (
        <PatientsPage tests={list.tests} test={test} onTest={setTest} demo={list.demo} />
      )}
    </main>
  )
}
