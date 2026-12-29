import { useState } from 'react'
import { useWidth } from './useWidth'

const HEIGHT = 260
const PAD = { top: 12, right: 16, bottom: 40, left: 44 }

export interface Curve {
  name: string
  rejects: number[]
}

/** Chance that a run is rejected, by size of shift, for one or two options. */
export default function PowerChart({
  shifts,
  curves,
  critical,
}: {
  shifts: number[]
  curves: Curve[]
  critical: number
}) {
  const [ref, width] = useWidth()
  const [active, setActive] = useState<number | null>(null)
  const most = shifts[shifts.length - 1] ?? 1
  const innerWidth = width - PAD.left - PAD.right
  const x = (shift: number) => PAD.left + (shift / most) * innerWidth
  const y = (chance: number) => PAD.top + (1 - chance) * (HEIGHT - PAD.top - PAD.bottom)
  const shift = active === null ? undefined : shifts[active]

  return (
    <div>
      <ul className="legend">
        {curves.map((curve, i) => (
          <li key={curve.name}>
            <span className={`key series-${i + 1}`} /> {curve.name}
          </li>
        ))}
      </ul>
      <div className="chart" ref={ref}>
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label="Chance that a run is rejected, by size of shift"
          onPointerMove={(event) => {
            const left = event.clientX - event.currentTarget.getBoundingClientRect().left
            const index = Math.round(((left - PAD.left) / innerWidth) * (shifts.length - 1))
            setActive(Math.min(shifts.length - 1, Math.max(0, index)))
          }}
          onPointerLeave={() => setActive(null)}
        >
          {[0, 0.5, 0.9, 1].map((chance) => (
            <g key={chance}>
              <line
                className="limit"
                x1={PAD.left}
                x2={width - PAD.right}
                y1={y(chance)}
                y2={y(chance)}
              />
              <text x={PAD.left - 6} y={y(chance)} textAnchor="end" dominantBaseline="middle">
                {chance * 100}%
              </text>
            </g>
          ))}
          {[0, 1, 2, 3, 4, 5, 6].map((tick) => (
            <text key={tick} x={x(tick)} y={HEIGHT - 22} textAnchor="middle">
              {tick}
            </text>
          ))}
          <text x={PAD.left + innerWidth / 2} y={HEIGHT - 4} textAnchor="middle">
            Shift, in SD
          </text>
          {critical <= most && (
            <>
              <line
                className="critical"
                x1={x(critical)}
                x2={x(critical)}
                y1={PAD.top}
                y2={y(0)}
              />
              <text
                x={x(critical) + (critical > most / 2 ? -6 : 6)}
                y={y(0.06)}
                textAnchor={critical > most / 2 ? 'end' : 'start'}
              >
                Must catch {critical} SD
              </text>
            </>
          )}
          {curves.map((curve, i) => (
            <polyline
              key={curve.name}
              className={`curve series-${i + 1}`}
              points={curve.rejects.map((r, j) => `${x(shifts[j] ?? 0)},${y(r)}`).join(' ')}
            />
          ))}
          {shift !== undefined && (
            <line className="cross" x1={x(shift)} x2={x(shift)} y1={PAD.top} y2={y(0)} />
          )}
        </svg>
        {shift !== undefined && active !== null && (
          <div
            className="tooltip"
            style={x(shift) > width / 2 ? { right: width - x(shift) + 10 } : { left: x(shift) + 10 }}
          >
            Shift of {shift} SD
            {curves.map((curve, i) => (
              <div key={curve.name}>
                <span className={`key series-${i + 1}`} />{' '}
                <strong>{Math.round((curve.rejects[active] ?? 0) * 100)}%</strong> {curve.name}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
