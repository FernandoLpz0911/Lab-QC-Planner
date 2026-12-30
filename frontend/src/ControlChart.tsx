import { useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import type { Run } from './api'
import { useWidth } from './useWidth'

const HEIGHT = 210
const PAD = { top: 12, right: 52, bottom: 26, left: 12 }

const shortDate = (when: string) =>
  new Date(when.replace(' ', 'T')).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })

/** Levey-Jennings chart: every control result of one level, in SDs from its target. */
export default function ControlChart({ runs, level }: { runs: Run[]; level: number }) {
  const [ref, width] = useWidth()
  const [active, setActive] = useState<number | null>(null)

  const points = runs.flatMap((run) => {
    const control = run.controls.find((c) => c.level === level)
    if (!control || control.z === null) return []
    const rules = run.broken.filter((b) => b.levels.includes(level)).map((b) => b.rule)
    return [{ when: run.measured_at, value: control.value, lot: control.lot, z: control.z, rules }]
  })
  if (points.length === 0) {
    return <p className="note">Level {level} needs 20 results before it can be charted.</p>
  }

  // Taken over all levels, so the charts can be compared by eye.
  const scores = runs.flatMap((run) => run.controls.map((c) => Math.abs(c.z ?? 0)))
  const limit = Math.max(3.5, ...scores) + 0.3
  const innerWidth = width - PAD.left - PAD.right
  const x = (i: number) => PAD.left + (innerWidth * (i + 0.5)) / points.length
  const y = (z: number) =>
    PAD.top + ((limit - z) / (2 * limit)) * (HEIGHT - PAD.top - PAD.bottom)

  function onPointerMove(event: PointerEvent<SVGSVGElement>) {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left - PAD.left
    const index = Math.floor((left / innerWidth) * points.length)
    setActive(Math.min(points.length - 1, Math.max(0, index)))
  }

  function onKeyDown(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (!step) return
    event.preventDefault()
    setActive((i) => Math.min(points.length - 1, Math.max(0, (i ?? points.length) + step)))
  }

  const shown = active === null ? undefined : points[active]
  const ticks = points
    .map((point, i) => ({ i, label: shortDate(point.when) }))
    .filter(({ i }) => i % Math.ceil(points.length / (innerWidth / 90)) === 0)
  const rejected = points.filter((p) => p.rules.length > 0).length

  return (
    <div className="chart" ref={ref}>
      <svg
        width={width}
        height={HEIGHT}
        role="img"
        aria-label={`Level ${level}: ${points.length} results, ${rejected} part of a rejected run. Use the arrow keys to read them.`}
        tabIndex={0}
        onPointerMove={onPointerMove}
        onPointerLeave={() => setActive(null)}
        onKeyDown={onKeyDown}
        onBlur={() => setActive(null)}
      >
        {[-3, -2, 0, 2, 3].map((sd) => (
          <g key={sd}>
            <line
              className={sd === 0 ? 'mean' : 'limit'}
              x1={PAD.left}
              x2={width - PAD.right}
              y1={y(sd)}
              y2={y(sd)}
            />
            <text x={width - PAD.right + 6} y={y(sd)} dominantBaseline="middle">
              {sd === 0 ? 'Mean' : `${sd > 0 ? '+' : '\u2212'}${Math.abs(sd)} SD`}
            </text>
          </g>
        ))}
        {ticks.map(({ i, label }) => (
          <text key={i} x={x(i)} y={HEIGHT - 6} textAnchor="middle">
            {label}
          </text>
        ))}
        {active !== null && (
          <line className="cross" x1={x(active)} x2={x(active)} y1={PAD.top} y2={y(-limit)} />
        )}
        <polyline
          className="line"
          points={points.map((p, i) => `${x(i)},${y(p.z)}`).join(' ')}
        />
        {points.map((p, i) =>
          p.rules.length > 0 ? (
            <rect
              key={p.when}
              className="rejected"
              x={x(i) - 4.5}
              y={y(p.z) - 4.5}
              width={9}
              height={9}
              transform={`rotate(45 ${x(i)} ${y(p.z)})`}
            />
          ) : (
            <circle key={p.when} className="point" cx={x(i)} cy={y(p.z)} r={2.5} />
          ),
        )}
      </svg>
      {shown && active !== null && (
        <div
          className="tooltip"
          role="status"
          style={x(active) > width / 2 ? { right: width - x(active) + 10 } : { left: x(active) + 10 }}
        >
          <strong>{shown.value}</strong> ({shown.z > 0 ? '+' : ''}
          {shown.z} SD)
          <br />
          {shortDate(shown.when)}, lot {shown.lot}
          {shown.rules.length > 0 && (
            <>
              <br />
              Breaks {shown.rules.join(', ')}
            </>
          )}
        </div>
      )}
    </div>
  )
}
