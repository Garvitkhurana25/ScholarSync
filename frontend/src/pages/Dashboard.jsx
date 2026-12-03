import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import AutoApplyPanel from '../components/AutoApplyPanel'
import OpportunityCard from '../components/OpportunityCard'
import { useAuth } from '../context/AuthContext'

export default function Dashboard() {
  const { user } = useAuth()
  const [opportunities, setOpportunities] = useState([])
  const [notifications, setNotifications] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    api
      .get('/opportunities/')
      .then((data) => {
        setOpportunities(data)
        setLoading(false)
      })
      .catch((err) => {
        setError(err.message)
        setLoading(false)
      })
  }, [])

  // When logged in, fetch the student's notifications so matched
  // opportunities can be highlighted on the dashboard.
  useEffect(() => {
    if (!user) return
    api
      .get('/notifications/')
      .then(setNotifications)
      .catch(() => setNotifications([]))
  }, [user])

  const matchedIds = useMemo(
    () => new Set(notifications.map((n) => n.opportunity?.id).filter(Boolean)),
    [notifications],
  )

  const typeCount = useMemo(
    () => new Set(opportunities.map((o) => o.opportunity_type)).size,
    [opportunities],
  )

  return (
    <div>
      {/* Hero */}
      <section className="relative mb-10 overflow-hidden rounded-2xl border border-hairline bg-linear-to-br from-terra-100/60 via-linen to-paper-2 px-8 py-10 md:px-12 md:py-12">
        <span
          aria-hidden
          className="pointer-events-none absolute -right-4 -top-14 select-none font-serif text-[11rem] leading-none text-terra-400/[0.07]"
        >
          S
        </span>
        <p className="mb-3 flex items-center gap-3 text-[11px] font-semibold uppercase tracking-[0.35em] text-terra-400">
          <span className="h-px w-8 bg-terra-400/50" />
          The Scholar&rsquo;s Ledger
        </p>
        <h1 className="font-serif text-3xl font-bold leading-tight text-ink md:text-[2.75rem]">
          Internships &amp; scholarships,
          <br className="hidden md:block" /> gathered <span className="italic text-terra-400">for you</span>.
        </h1>
        <p className="mt-4 max-w-xl text-sm leading-relaxed text-ink-500 md:text-base">
          Scraped from across the web each day and matched to your skills, interests and
          resume — so the opportunities that fit find you first.
        </p>
        {!loading && !error && opportunities.length > 0 && (
          <div className="mt-7 flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-2.5 rounded-full border border-terra-400/40 bg-paper/50 px-4 py-1.5">
              <span className="font-serif text-lg font-bold text-terra-400">{opportunities.length}</span>
              <span className="text-xs text-ink-500">open opportunities</span>
            </span>
            <span className="inline-flex items-center gap-2.5 rounded-full border border-terra-400/40 bg-paper/50 px-4 py-1.5">
              <span className="font-serif text-lg font-bold text-terra-400">{typeCount}</span>
              <span className="text-xs text-ink-500">opportunity type{typeCount === 1 ? '' : 's'}</span>
            </span>
            <span className="inline-flex items-center gap-2.5 rounded-full border border-hairline bg-paper/50 px-4 py-1.5 text-xs text-ink-500">
              ✦ collected automatically by RPA bots
            </span>
          </div>
        )}
      </section>

      {user && <AutoApplyPanel />}

      {user && (
        <Link
          to="/internships"
          className="mb-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-terra-200 bg-terra-50/40 px-6 py-4 transition hover:border-terra-400/60"
        >
          <span>
            <span className="block font-serif text-lg font-semibold text-ink">Apply with ScholarSync</span>
            <span className="text-sm text-ink-500">See internships matched to your resume and prepare applications.</span>
          </span>
          <span className="text-sm font-semibold text-terra-400">Internship matches →</span>
        </Link>
      )}

      {/* Body */}
      {loading ? (
        <p className="text-ink-500">Loading opportunities…</p>
      ) : error ? (
        <p className="text-rust-500">Failed to load opportunities: {error}</p>
      ) : opportunities.length === 0 ? (
        <div className="rounded-xl border border-hairline bg-linen p-10 text-center">
          <p className="font-serif text-lg font-semibold text-ink-700">No opportunities yet.</p>
          <p className="mx-auto mt-2 max-w-md text-sm text-ink-500">
            Run your scraper, or add entries via Django Admin, and this ledger will fill up.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
          {opportunities.map((item) => (
            <OpportunityCard key={item.id} item={item} matched={matchedIds.has(item.id)} />
          ))}
        </div>
      )}
    </div>
  )
}
