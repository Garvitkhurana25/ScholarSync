const LEVEL = { info: 'text-ink-700', warning: 'text-honey-500', error: 'text-rust-500' }

function clock(iso) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString([], { hour12: false })
}

export default function ApplicationTimeline({ logs = [] }) {
  if (!logs.length) return <p className="text-sm text-ink-400">No activity yet.</p>
  return (
    <ol className="max-h-72 space-y-1 overflow-y-auto font-mono text-xs">
      {logs.map((entry) => (
        <li key={entry.id} className="flex gap-3">
          <time className="shrink-0 text-ink-400">{clock(entry.created_at)}</time>
          <span className={LEVEL[entry.level] || LEVEL.info}>{entry.message}</span>
        </li>
      ))}
    </ol>
  )
}
