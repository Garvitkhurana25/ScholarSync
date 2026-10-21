// Live view of the browser automation (the browser itself is visible on screen).
const SEGMENTS = 10

export default function AutomationStatus({ application }) {
  const { internship, progress, current_step: step, counts, browser_alive: alive, status } = application
  const running = status === 'preparing'
  const bars = Math.round((progress / 100) * SEGMENTS)

  return (
    <div className="rounded-xl border border-terra-200 bg-terra-50/40 p-5">
      <div className="mb-3 flex items-center gap-2">
        <span
          className={`h-2.5 w-2.5 rounded-full ${running ? 'animate-pulse bg-terra-400' : alive ? 'bg-sage-500' : 'bg-ink-400'}`}
        />
        <h3 className="font-serif text-lg font-semibold text-ink">
          {running ? 'Browser Automation Running' : alive ? 'Browser open — waiting for you' : 'Browser Automation'}
        </h3>
      </div>
      <dl className="grid gap-x-8 gap-y-1 text-sm sm:grid-cols-2">
        <div className="flex gap-2"><dt className="text-ink-400">Website:</dt><dd className="capitalize text-ink">{internship.source || '—'}</dd></div>
        <div className="flex gap-2"><dt className="text-ink-400">Current step:</dt><dd className="text-ink">{step || '—'}</dd></div>
        <div className="flex gap-2"><dt className="text-ink-400">Fields detected:</dt><dd className="text-ink">{counts.detected}</dd></div>
        <div className="flex gap-2"><dt className="text-ink-400">Fields completed:</dt><dd className="text-ink">{counts.completed}</dd></div>
        <div className="flex gap-2"><dt className="text-ink-400">Needs review:</dt><dd className="text-ink">{counts.needs_review}</dd></div>
      </dl>
      <div className="mt-4 flex items-center gap-3 text-sm text-ink-700">
        <span className="font-mono tracking-tighter text-terra-400" aria-hidden>
          {'█'.repeat(bars)}{'░'.repeat(SEGMENTS - bars)}
        </span>
        <span>{progress}%</span>
      </div>
      <div
        className="mt-2 h-1.5 overflow-hidden rounded-full bg-paper-2"
        role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}
      >
        <div className="h-full bg-terra-500 transition-all" style={{ width: `${progress}%` }} />
      </div>
      <p className="mt-3 text-xs text-ink-400">
        A Chrome window opened on this computer. You can watch it — and take over — at any time.
      </p>
    </div>
  )
}
