import { useEffect, useMemo, useState } from 'react'
import { api } from '../api/client'
import InternshipCard from '../components/InternshipCard'
import InternshipDetails from '../components/InternshipDetails'

const SORTS = {
  match: (a, b) => b.match.score - a.match.score,
  recent: (a, b) => String(b.posted_at).localeCompare(String(a.posted_at)),
  title: (a, b) => a.title.localeCompare(b.title),
}

export default function Internships() {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [showAll, setShowAll] = useState(false)
  const [query, setQuery] = useState('')
  const [source, setSource] = useState('')
  const [minMatch, setMinMatch] = useState(0)
  const [sort, setSort] = useState('match')
  const [detailsId, setDetailsId] = useState(null)

  useEffect(() => {
    let cancelled = false
    api.get(`/internships/matches/${showAll ? '?all=1' : ''}`)
      .then((data) => { if (!cancelled) { setItems(data); setError(null) } })
      .catch((e) => { if (!cancelled) setError(e.message) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [showAll])

  const sources = useMemo(() => [...new Set(items.map((i) => i.source).filter(Boolean))].sort(), [items])

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    return items
      .filter((i) => !source || i.source === source)
      .filter((i) => i.match.score >= minMatch)
      .filter((i) => !q || [i.title, i.company, i.location, ...i.skills].join(' ').toLowerCase().includes(q))
      .sort(SORTS[sort])
  }, [items, query, source, minMatch, sort])

  const field = 'rounded border border-hairline bg-white px-3 py-2 text-sm text-ink'

  return (
    <div>
      <header className="mb-6">
        <h1 className="font-serif text-3xl font-bold text-ink">Internship Matches</h1>
        <p className="mt-1 text-sm text-ink-500">
          Internships that fit your resume and profile, scored by ScholarSync. Pick one to prepare an
          application — you review everything before it is submitted.
        </p>
      </header>

      <div className="mb-6 flex flex-wrap items-center gap-3">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search title, company, skill…"
          className={`${field} min-w-56 flex-1`}
        />
        <select value={source} onChange={(e) => setSource(e.target.value)} className={field} aria-label="Source">
          <option value="">All sources</option>
          {sources.map((s) => <option key={s} value={s} className="capitalize">{s}</option>)}
        </select>
        <select value={minMatch} onChange={(e) => setMinMatch(Number(e.target.value))} className={field} aria-label="Minimum match">
          <option value={0}>Any match</option>
          <option value={50}>50%+ match</option>
          <option value={75}>75%+ match</option>
        </select>
        <select value={sort} onChange={(e) => setSort(e.target.value)} className={field} aria-label="Sort">
          <option value="match">Best match</option>
          <option value="recent">Most recent</option>
          <option value="title">Title A–Z</option>
        </select>
        <label className="flex items-center gap-2 text-sm text-ink-500">
          <input type="checkbox" checked={showAll} onChange={(e) => { setLoading(true); setShowAll(e.target.checked) }} />
          Show all internships
        </label>
      </div>

      {loading ? (
        <p className="text-ink-500">Loading matches…</p>
      ) : error ? (
        <p className="text-rust-500">Failed to load internships: {error}</p>
      ) : visible.length === 0 ? (
        <div className="rounded-xl border border-hairline bg-linen p-10 text-center">
          <p className="font-serif text-lg font-semibold text-ink-700">No matching internships.</p>
          <p className="mx-auto mt-2 max-w-md text-sm text-ink-500">
            Add skills or upload a resume on your profile, or tick “Show all internships”.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
          {visible.map((item) => (
            <InternshipCard key={item.id} item={item} onDetails={(i) => setDetailsId(i.id)} />
          ))}
        </div>
      )}

      {detailsId && <InternshipDetails internshipId={detailsId} onClose={() => setDetailsId(null)} />}
    </div>
  )
}
