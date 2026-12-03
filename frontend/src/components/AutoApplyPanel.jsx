import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../context/AuthContext'
import ApplicationStatusBadge from './ApplicationStatusBadge'
import MatchScore from './MatchScore'

const MAX_BATCH = 3
const BUSY = (app) => app && (app.status === 'preparing' || app.queued)

function Toggle({ label, hint, checked, onChange, disabled }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <input
        type="checkbox" role="switch" className="mt-1" checked={checked} disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        <span className="block text-sm font-medium text-ink">{label}: {checked ? 'ON' : 'OFF'}</span>
        <span className="block text-xs text-ink-400">{hint}</span>
      </span>
    </label>
  )
}

// "Automatic Applications": matched internships on supported public application
// forms, applied to with one click (or a few at once, one after another).
export default function AutoApplyPanel() {
  const { user, updateProfile } = useAuth()
  const profile = user?.profile || {}
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [busy, setBusy] = useState(false)
  const [selected, setSelected] = useState([])
  const [reviewing, setReviewing] = useState(false)

  const load = useCallback(async () => {
    try {
      const all = await api.get('/internships/matches/')
      setItems(all.filter((i) => i.auto_apply?.supported))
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

  // Keep statuses fresh while something is running or queued.
  const active = items.some((i) => BUSY(i.application))
  useEffect(() => {
    if (!active) return undefined
    const timer = setInterval(load, 3000)
    return () => clearInterval(timer)
  }, [active, load])

  const eligible = (i) => !i.application || !['submitted', 'preparing'].includes(i.application.status)
  const toggleSelected = (id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))
  const chosen = useMemo(() => items.filter((i) => selected.includes(i.id)), [items, selected])

  const start = async (ids) => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const { results } = await api.post('/applications/start/', { internship_ids: ids })
      const queued = results.filter((r) => r.result === 'queued').length
      const skipped = results.filter((r) => r.result !== 'queued')
      setNotice(
        `${queued} application${queued === 1 ? '' : 's'} started.` +
        (skipped.length ? ` ${skipped.map((r) => r.message).join(' ')}` : ''),
      )
      setSelected([])
      setReviewing(false)
      await load()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const saveSetting = async (patch) => {
    setError(null)
    try {
      await updateProfile(patch)
    } catch (e) {
      setError(e.message)
    }
  }

  const autoOn = profile.auto_apply_enabled !== false
  const hasResume = Boolean(profile.resume)
  const confirmOn = profile.require_confirmation !== false

  return (
    <section className="mb-10 rounded-xl border border-terra-200 bg-terra-50/30 p-6" aria-label="Automatic applications">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="font-serif text-2xl font-bold text-ink">Automatic Applications</h2>
          <p className="mt-1 max-w-xl text-sm text-ink-500">
            Apply with one click to internships whose application form is public — no login, registration or
            CAPTCHA. Your resume and profile fill the form in a visible browser.
          </p>
        </div>
        <div className="space-y-3">
          <Toggle
            label="Auto Apply" checked={autoOn} onChange={(v) => saveSetting({ auto_apply_enabled: v })}
            hint="Switch off to disable one-click applications."
          />
          <Toggle
            label="Require confirmation before submit" checked={confirmOn} disabled={!autoOn}
            onChange={(v) => saveSetting({ require_confirmation: v })}
            hint={confirmOn ? 'The form is filled, then you approve the final submit.' : 'Complete forms are submitted automatically.'}
          />
        </div>
      </div>

      {error && <p role="alert" className="mt-4 rounded-lg border border-rust-200 bg-rust-100/40 p-3 text-sm text-rust-500">{error}</p>}
      {notice && <p className="mt-4 rounded-lg border border-sage-200 bg-sage-100/40 p-3 text-sm text-sage-500">{notice}</p>}

      {loading ? (
        <p className="mt-4 text-sm text-ink-500">Loading…</p>
      ) : items.length === 0 ? (
        <p className="mt-4 text-sm text-ink-500">
          No matched internships with a supported application page yet. 
          {/* <code className="text-terra-400">python manage.py seed_demo_internships</code> for demo pages. */}
        </p>
      ) : (
        <>
          <ul className="mt-5 grid gap-4 md:grid-cols-2">
            {items.map((item) => {
              const app = item.application
              const submitted = app?.status === 'submitted'
              return (
                <li key={item.id} className="rounded-lg border border-hairline bg-linen p-4">
                  <div className="flex items-start justify-between gap-3">
                    <label className="flex items-start gap-2">
                      <input
                        type="checkbox" aria-label={`Select ${item.title}`} className="mt-1"
                        disabled={!eligible(item) || !autoOn}
                        checked={selected.includes(item.id)} onChange={() => toggleSelected(item.id)}
                      />
                      <span>
                        <span className="block font-serif text-lg font-bold text-ink">{item.title}</span>
                        <span className="block text-sm text-ink-700">{item.company || 'Company not listed'}</span>
                      </span>
                    </label>
                    <ApplicationStatusBadge status={app ? app.status : 'ready'} queued={app?.queued} />
                  </div>
                  <dl className="mt-3 space-y-1 text-sm">
                    <div className="flex gap-2"><dt className="w-20 text-ink-400">Website</dt><dd className="text-ink">{item.auto_apply.label}</dd></div>
                    <div className="flex gap-2"><dt className="w-20 text-ink-400">Resume</dt><dd className={hasResume ? 'text-ink' : 'text-rust-500'}>
                      {hasResume ? (app?.resume_name || 'Your profile resume') : 'Please upload your resume in your profile'}
                    </dd></div>
                  </dl>
                  <div className="mt-3"><MatchScore score={item.match.score} compact /></div>
                  {app?.error_message && ['failed', 'blocked'].includes(app.status) && (
                    <p className="mt-2 text-sm text-rust-500">Reason: {app.error_message}</p>
                  )}
                  {submitted && app.confirmation_message && (
                    <p className="mt-2 text-sm text-sage-500">✓ Application Submitted Successfully — {app.confirmation_message}</p>
                  )}
                  <div className="mt-4 flex flex-wrap items-center gap-3">
                    {submitted ? (
                      <span className="rounded-md border border-sage-200 bg-sage-100 px-4 py-2 text-sm font-semibold text-sage-500">Already Applied</span>
                    ) : (
                      <button
                        type="button"
                        disabled={busy || !autoOn || !hasResume || BUSY(app)}
                        onClick={() => start([item.id])}
                        className="rounded-md bg-linear-to-r from-terra-600 to-terra-500 px-4 py-2 text-sm font-semibold text-paper transition hover:from-terra-500 hover:to-terra-400 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {app && ['failed', 'blocked', 'needs_review'].includes(app.status) ? 'Retry' : 'Apply Automatically'}
                      </button>
                    )}
                    {app && <Link to={`/applications/new/${item.id}`} className="text-sm text-terra-400 hover:text-terra-500">View</Link>}
                  </div>
                </li>
              )
            })}
          </ul>

          <div className="mt-5 flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={busy || !autoOn || chosen.length === 0 || chosen.length > MAX_BATCH}
              onClick={() => setReviewing(true)}
              className="rounded-md border border-terra-400/60 px-4 py-2 text-sm font-semibold text-terra-400 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Review selected ({chosen.length})
            </button>
            <span className="text-xs text-ink-400">Up to {MAX_BATCH} at a time; they run one after another.</span>
          </div>
        </>
      )}

      {reviewing && (
        <div className="fixed inset-0 z-20 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Review selected applications">
          <div className="w-full max-w-md rounded-xl border border-hairline bg-linen p-6 shadow-xl">
            <h3 className="font-serif text-xl font-semibold text-ink">Review selected applications</h3>
            <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm text-ink-700">
              {chosen.map((c) => <li key={c.id}>{c.title} — {c.company || 'Company not listed'}</li>)}
            </ol>
            <p className="mt-3 text-xs text-ink-400">
              {confirmOn
                ? 'Each form will be filled in order; you approve every final submit.'
                : 'Complete forms will be submitted automatically, one after another.'}
            </p>
            <div className="mt-5 flex justify-end gap-3">
              <button type="button" onClick={() => setReviewing(false)} className="rounded-md border border-hairline px-4 py-2 text-sm text-ink-700">Cancel</button>
              <button
                type="button" disabled={busy} onClick={() => start(chosen.map((c) => c.id))}
                className="rounded-md bg-linear-to-r from-terra-600 to-terra-500 px-4 py-2 text-sm font-semibold text-paper disabled:opacity-50"
              >
                Start Auto Apply
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
