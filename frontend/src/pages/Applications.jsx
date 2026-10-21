import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import ApplicationStatusBadge from '../components/ApplicationStatusBadge'
import { STATUS_META, STATUS_ORDER, formatDate } from '../utils/applications'

const DATE_RANGES = [
  ['', 'Any time'],
  ['7', 'Last 7 days'],
  ['30', 'Last 30 days'],
  ['90', 'Last 90 days'],
]

const SORTS = {
  recent: (a, b) => String(b.updated_at).localeCompare(String(a.updated_at)),
  match: (a, b) => b.match_score - a.match_score,
  status: (a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status),
  title: (a, b) => a.internship.title.localeCompare(b.internship.title),
}

function actionFor(app) {
  if (app.status === 'submitted') return 'View Application'
  if (app.status === 'withdrawn') return 'View Application'
  if (app.status === 'failed' || app.status === 'blocked') return 'View Application'
  return 'Continue Application'
}

export default function Applications() {
  const [apps, setApps] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [source, setSource] = useState('')
  const [range, setRange] = useState('')
  const [sort, setSort] = useState('recent')
  const [retrying, setRetrying] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [now] = useState(() => Date.now()) // fixed at page load; keeps render pure

  const load = useCallback(async () => {
    try {
      setApps(await api.get('/applications/'))
      setError(null)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  // Bootstrap fetch: state is only set after the awaited network call.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { load() }, [load])

  // Refresh while an automatic application is running or queued.
  const active = apps.some((a) => a.status === 'preparing' || a.queued)
  useEffect(() => {
    if (!active) return undefined
    const timer = setInterval(load, 3000)
    return () => clearInterval(timer)
  }, [active, load])

  const retry = async (id) => {
    setRetrying(id)
    setActionError(null)
    try {
      await api.post(`/applications/${id}/retry/`)
      await load()
    } catch (e) {
      setActionError(e.message)
    } finally {
      setRetrying(null)
    }
  }

  const sources = useMemo(() => [...new Set(apps.map((a) => a.internship.source).filter(Boolean))].sort(), [apps])
  const counts = useMemo(() => {
    const c = {}
    apps.forEach((a) => { c[a.status] = (c[a.status] || 0) + 1 })
    return c
  }, [apps])

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    const cutoff = range ? now - Number(range) * 86400000 : 0
    return apps
      .filter((a) => !status || a.status === status)
      .filter((a) => !source || a.internship.source === source)
      .filter((a) => !cutoff || new Date(a.submitted_at || a.updated_at).getTime() >= cutoff)
      .filter((a) => !q || `${a.internship.title} ${a.internship.company}`.toLowerCase().includes(q))
      .sort(SORTS[sort])
  }, [apps, query, status, source, range, sort, now])

  const field = 'rounded border border-hairline bg-white px-3 py-2 text-sm text-ink'

  return (
    <div>
      <header className="mb-6">
        <h1 className="font-serif text-3xl font-bold text-ink">Applications</h1>
        <p className="mt-1 text-sm text-ink-500">Every internship you started with ScholarSync, and where it stands.</p>
      </header>

      {apps.length > 0 && (
        <div className="mb-5 flex flex-wrap gap-2">
          {STATUS_ORDER.filter((s) => counts[s]).map((s) => (
            <button
              key={s} type="button" onClick={() => setStatus(status === s ? '' : s)}
              className={`rounded-full border px-3 py-1 text-xs ${status === s ? 'border-terra-400 bg-terra-100 text-terra-400' : 'border-hairline text-ink-500 hover:border-terra-400/50'}`}
            >
              {STATUS_META[s].label} · {counts[s]}
            </button>
          ))}
        </div>
      )}

      <div className="mb-6 flex flex-wrap items-center gap-3">
        <input
          type="search" value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder="Search title or company…" className={`${field} min-w-56 flex-1`}
        />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className={field} aria-label="Status">
          <option value="">All statuses</option>
          {STATUS_ORDER.map((s) => <option key={s} value={s}>{STATUS_META[s].label}</option>)}
        </select>
        <select value={source} onChange={(e) => setSource(e.target.value)} className={field} aria-label="Source">
          <option value="">All sources</option>
          {sources.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <select value={range} onChange={(e) => setRange(e.target.value)} className={field} aria-label="Date">
          {DATE_RANGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <select value={sort} onChange={(e) => setSort(e.target.value)} className={field} aria-label="Sort">
          <option value="recent">Recently updated</option>
          <option value="match">Best match</option>
          <option value="status">Status</option>
          <option value="title">Title A–Z</option>
        </select>
      </div>

      {actionError && <p role="alert" className="mb-4 text-sm text-rust-500">{actionError}</p>}

      {loading ? (
        <p className="text-ink-500">Loading applications…</p>
      ) : error ? (
        <p className="text-rust-500">Failed to load applications: {error}</p>
      ) : apps.length === 0 ? (
        <div className="rounded-xl border border-hairline bg-linen p-10 text-center">
          <p className="font-serif text-lg font-semibold text-ink-700">No applications yet.</p>
          <Link to="/internships" className="mt-3 inline-block text-sm text-terra-400 hover:text-terra-500">
            Browse internship matches →
          </Link>
        </div>
      ) : visible.length === 0 ? (
        <p className="text-ink-500">No applications match these filters.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-hairline bg-linen">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-hairline text-left text-ink-500">
                {['Internship', 'Company', 'Website', 'Applied Date', 'Resume', 'Status', 'Confirmation', 'Actions'].map((h) => (
                  <th key={h} className="p-3 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((a) => (
                <tr key={a.id} className="border-b border-hairline align-top last:border-0">
                  <td className="p-3 font-medium text-ink">{a.internship.title}</td>
                  <td className="p-3 text-ink-700">{a.internship.company || '—'}</td>
                  <td className="p-3 text-ink-700">{a.website_label || '—'}</td>
                  <td className="p-3 text-ink-500">{a.submitted_at ? formatDate(a.submitted_at) : '—'}</td>
                  <td className="p-3 text-ink-500">{a.resume_name || '—'}</td>
                  <td className="p-3"><ApplicationStatusBadge status={a.status} queued={a.queued} /></td>
                  <td className="max-w-xs p-3">
                    {a.status === 'submitted' && <span className="text-sage-500">{a.confirmation_message || 'Submitted'}</span>}
                    {['failed', 'blocked'].includes(a.status) && <span className="text-rust-500">Reason: {a.error_message || 'Unknown'}</span>}
                    {a.status === 'needs_review' && (
                      <span className="text-honey-500">{a.counts.needs_review} field{a.counts.needs_review === 1 ? '' : 's'} need review</span>
                    )}
                  </td>
                  <td className="whitespace-nowrap p-3">
                    <Link to={`/applications/new/${a.internship.id}`} className="mr-3 text-terra-400 hover:text-terra-500">
                      {actionFor(a)}
                    </Link>
                    {a.auto && ['failed', 'blocked', 'needs_review'].includes(a.status) && (
                      <button
                        type="button" disabled={retrying === a.id} onClick={() => retry(a.id)}
                        className="rounded border border-hairline px-2 py-1 text-ink-700 hover:border-terra-400/60 disabled:opacity-50"
                      >
                        Retry
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
