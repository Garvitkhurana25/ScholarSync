// Backend-computed compatibility. `detail` is optional: when given, shows the
// matched / weak / missing skill lists (the score itself is never recomputed here).
function scoreTone(score) {
  if (score >= 75) return 'text-sage-500 border-sage-200 bg-sage-100'
  if (score >= 50) return 'text-honey-500 border-honey-200 bg-honey-100'
  return 'text-ink-500 border-hairline bg-paper-2'
}

export default function MatchScore({ score = 0, label = 'Match', detail, compact = false }) {
  const value = Math.round(score)
  return (
    <div>
      <div className="flex items-center gap-3">
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-semibold ${scoreTone(value)}`}
        >
          {label}: {value}%
        </span>
        {!compact && (
          <div className="h-1.5 w-28 overflow-hidden rounded-full bg-paper-2" aria-hidden>
            <div className="h-full rounded-full bg-terra-500" style={{ width: `${value}%` }} />
          </div>
        )}
      </div>
      {detail && (
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-sage-500">Matched skills</p>
            {detail.matched?.length ? (
              <ul className="space-y-0.5 text-sm text-ink-700">
                {detail.matched.map((s) => <li key={s}><span className="text-sage-500">✓</span> {s}</li>)}
              </ul>
            ) : <p className="text-sm text-ink-400">None detected</p>}
          </div>
          <div>
            <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-honey-500">Missing / weak skills</p>
            {detail.missing?.length || detail.weak?.length ? (
              <ul className="space-y-0.5 text-sm text-ink-700">
                {(detail.weak || []).map((s) => (
                  <li key={s}><span className="text-honey-500">◐</span> {s} <span className="text-xs text-ink-400">(only mentioned in resume)</span></li>
                ))}
                {(detail.missing || []).map((s) => <li key={s}><span className="text-ink-400">○</span> {s}</li>)}
              </ul>
            ) : <p className="text-sm text-ink-400">Nothing missing</p>}
          </div>
        </div>
      )}
    </div>
  )
}
