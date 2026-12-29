import { useState } from 'react'
import type { FormEvent } from 'react'
import { clearTarget, setTarget } from './api'
import type { Lot } from './api'

/** The mean and SD each lot is judged against. A lab usually has its own. */
export default function Targets({ test, analyzer, lots, onSaved }: {
  test: string
  analyzer: string
  lots: Lot[]
  onSaved: () => void
}) {
  return (
    <details>
      <summary>Targets</summary>
      <p className="note">
        Until you enter your own, a lot is judged against the mean and SD of its first 20 results.
        A change applies to old results too.
      </p>
      {lots.map((lot) => (
        <TargetForm
          key={`${test} ${analyzer} ${lot.level} ${lot.lot} ${lot.mean} ${lot.sd}`}
          test={test}
          analyzer={analyzer}
          lot={lot}
          onSaved={onSaved}
        />
      ))}
    </details>
  )
}

function source({ assigned, mean, results }: Lot) {
  if (assigned) return 'Entered by you'
  return mean === null ? `${results} of 20 results so far` : 'From the first 20 results'
}

const short = (value: number | null) => (value === null ? '' : String(Number(value.toPrecision(5))))

function TargetForm({ test, analyzer, lot, onSaved }: {
  test: string
  analyzer: string
  lot: Lot
  onSaved: () => void
}) {
  const [mean, setMean] = useState(short(lot.mean))
  const [sd, setSd] = useState(short(lot.sd))
  const [error, setError] = useState('')
  const name = `Level ${lot.level}, lot ${lot.lot}`

  const run = (work: Promise<unknown>) =>
    work.then(onSaved).catch((problem: Error) => setError(problem.message))

  function save(event: FormEvent) {
    event.preventDefault()
    const target = { analyzer, level: lot.level, lot: lot.lot, mean: Number(mean), sd: Number(sd) }
    void run(setTarget(test, target))
  }

  return (
    <form className="target" onSubmit={save} aria-label={name}>
      <span>
        {name}
        <small className="note">{source(lot)}</small>
      </span>
      <label>
        Mean
        <input type="number" step="any" required value={mean} onChange={(e) => setMean(e.target.value)} />
      </label>
      <label>
        SD
        <input
          type="number"
          step="any"
          required
          value={sd}
          onChange={(e) => setSd(e.target.value)}
        />
      </label>
      <button className="solid">Save</button>
      {lot.assigned && (
        <button type="button" className="link" onClick={() => void run(clearTarget(test, analyzer, lot))}>
          Use the first 20 results
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </form>
  )
}
