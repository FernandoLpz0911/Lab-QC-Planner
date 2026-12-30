import { useEffect, useState } from 'react'
import { getAnalyzers } from './api'
import type { AnalyzerLevel, TestList } from './api'

const signed = (value: number) => `${value > 0 ? '+' : ''}${value}%`

/** Every analyzer that runs the test, side by side for each control level. */
export default function Analyzers({ test, list }: { test: string; list: TestList }) {
  const [rows, setRows] = useState<AnalyzerLevel[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let current = true
    getAnalyzers(test)
      .then((found) => current && setRows(found))
      .catch((e: Error) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [test, list])

  const levels = [...new Set(rows.map((row) => row.level))]
  return (
    <section>
      <h2>Compare analyzers</h2>
      {error && <p role="alert">{error}</p>}
      {levels.map((level) => (
        <p key={level}>{gap(rows.filter((row) => row.level === level))}</p>
      ))}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Level</th>
              <th>Analyzer</th>
              <th className="number">CV</th>
              <th className="number">Mean of the shared lot</th>
              <th className="number">Difference from the average</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={`${row.level} ${row.analyzer}`}>
                <td>{row.level}</td>
                <td>{row.analyzer || 'No name'}</td>
                <td className="number">{row.cv === null ? '' : `${row.cv}%`}</td>
                <td className="number">{row.lot_mean}</td>
                <td className="number">{row.difference !== null && signed(row.difference)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        Control material can act differently from patient samples, so confirm a difference with
        patient samples run on both.
      </p>
    </section>
  )
}

function gap(rows: AnalyzerLevel[]): string {
  const { level, allowable } = rows[0]!
  const compared = rows.filter((row) => row.difference !== null)
  if (compared.length < 2) return `Level ${level}: no lot was measured on two analyzers.`
  const values = compared.map((row) => row.difference!)
  const apart = (Math.max(...values) - Math.min(...values)).toFixed(1)
  const limit = allowable === null ? '' : ` The allowable error is ${allowable.toFixed(1)}%.`
  return `Level ${level}, lot ${compared[0]!.lot}: up to ${apart}% apart.${limit}`
}
