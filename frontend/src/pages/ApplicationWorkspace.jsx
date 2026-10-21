import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import ApplicationProgress from '../components/ApplicationProgress'
import ApplicationStatusBadge from '../components/ApplicationStatusBadge'
import ApplicationTimeline from '../components/ApplicationTimeline'
import AutomationStatus from '../components/AutomationStatus'
import CandidateInformation from '../components/CandidateInformation'
import DetectedField from '../components/DetectedField'
import MatchScore from '../components/MatchScore'
import ReviewField from '../components/ReviewField'

// Common questions. Answers are the student's own words; the bot never invents them.
const QUESTIONS = [
  ['why_hire', 'Why should we hire you?', 3],
  ['why_join', 'Why do you want to join this company?', 3],
  ['expected_stipend', 'Expected stipend', 1],
  ['availability', 'Availability / start date', 1],
  ['relocation', 'Willing to relocate?', 1],
  ['notice_period', 'Notice period', 1],
  ['years_experience', 'Years of experience', 1],
]

const PANEL = 'rounded-xl border border-hairline bg-linen p-6'
const BTN_PRIMARY =
  'rounded-md bg-linear-to-r from-terra-600 to-terra-500 px-5 py-2.5 text-sm font-semibold text-paper transition hover:from-terra-500 hover:to-terra-400 disabled:cursor-not-allowed disabled:opacity-50'
const BTN_GHOST =
  'rounded-md border border-hairline px-4 py-2 text-sm text-ink-700 transition hover:border-terra-400/60 disabled:cursor-not-allowed disabled:opacity-50'

function Section({ title, children, action }) {
  return (
    <section className={PANEL}>
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.25em] text-terra-400">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

export default function ApplicationWorkspace() {
  const { internshipId } = useParams()
  const [app, setApp] = useState(null)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [busy, setBusy] = useState(false)

  const [answers, setAnswers] = useState({})
  const [answersTouched, setAnswersTouched] = useState(false)
  const [resumeOptions, setResumeOptions] = useState(null)
  const [showReview, setShowReview] = useState(false)
  const [edits, setEdits] = useState({})            // key -> { value, confirmed }
  const [confirmSubmit, setConfirmSubmit] = useState(false)
  const [approved, setApproved] = useState(false)
  const reviewRef = useRef(null)

  // Create (or fetch the existing) application for this internship.
  useEffect(() => {
    let cancelled = false
    api.post('/applications/', { internship_id: Number(internshipId) })
      .then((data) => { if (!cancelled) { setApp(data); setAnswers(data.answers || {}) } })
      .catch((e) => { if (!cancelled) setError(e.message) })
    return () => { cancelled = true }
  }, [internshipId])

  const appId = app?.id
  const status = app?.status
  const waitingForBrowser = status === 'preparing' || (status === 'ready' && app?.submit_requested_at)
  const live = waitingForBrowser || status === 'needs_review' || status === 'ready'

  // Poll while the browser is working (fast) or open for review (slow).
  const refresh = useCallback(async () => {
    if (!appId) return
    try {
      setApp(await api.get(`/applications/${appId}/`))
    } catch (e) {
      setError(e.message)
    }
  }, [appId])

  useEffect(() => {
    if (!live) return undefined
    const timer = setInterval(refresh, waitingForBrowser ? 2500 : 8000)
    return () => clearInterval(timer)
  }, [live, waitingForBrowser, refresh])

  const run = async (fn, success) => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const data = await fn()
      if (data?.id) setApp(data)
      if (success) setNotice(success)
      return data
    } catch (e) {
      setError(e.message)
      return null
    } finally {
      setBusy(false)
    }
  }

  const post = (action, body) => api.post(`/applications/${appId}/${action}/`, body)

  const saveDraft = () => run(async () => {
    const data = await api.patch(`/applications/${appId}/`, { answers })
    setAnswersTouched(false)
    return data
  }, 'Draft saved.')

  const startAutomation = async () => {
    if (answersTouched) await api.patch(`/applications/${appId}/`, { answers }).catch(() => null)
    await run(() => post('start-automation'))
  }

  const toggleResumeOptions = async () => {
    if (resumeOptions) { setResumeOptions(null); return }
    try {
      setResumeOptions((await api.get(`/applications/${appId}/resume/`)).options)
    } catch (e) { setError(e.message) }
  }

  const chooseResume = async (option) => {
    const data = await run(() => api.put(`/applications/${appId}/resume/`, { source: option.source, path: option.path }),
      `Resume changed to ${option.name}.`)
    if (data) setResumeOptions(null)
  }

  // ---- review -------------------------------------------------------------
  const reviewFields = useMemo(() => (app?.fields || []).filter((f) => f.requires_review), [app?.fields])
  const valueOf = (f) => edits[f.key]?.value ?? (f.user_value || f.value || '')
  const confirmedOf = (f) => edits[f.key]?.confirmed ?? f.reviewed
  const setEdit = (f, patch) => setEdits((prev) => ({
    ...prev, [f.key]: { value: valueOf(f), confirmed: confirmedOf(f), ...prev[f.key], ...patch },
  }))

  const saveReview = () => run(async () => {
    const fields = reviewFields.map((f) => ({ key: f.key, value: valueOf(f), confirmed: confirmedOf(f) }))
    const data = await post('review', { fields })
    setEdits({})
    return data
  }, 'Review saved.')

  const openReview = () => {
    setShowReview(true)
    setTimeout(() => reviewRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
  }

  const submit = async () => {
    const data = await run(() => post('submit', { approved: true }), 'Submitting in the browser…')
    if (data) { setConfirmSubmit(false); setApproved(false) }
  }

  // ---- render -------------------------------------------------------------
  if (error && !app) {
    return (
      <div className={PANEL}>
        <p className="text-rust-500">Could not open the application workspace: {error}</p>
        <Link to="/internships" className="mt-3 inline-block text-sm text-terra-400">← Back to internships</Link>
      </div>
    )
  }
  if (!app) return <p className="text-ink-500">Opening the application workspace…</p>

  const { internship, counts, candidate, match, resume } = app
  const terminal = status === 'submitted' || status === 'withdrawn'
  const profileMissing = (app.missing_profile_fields || []).filter((k) => k === 'name' || k === 'email')
  const canStart = !busy && resume.selected && profileMissing.length === 0 && !terminal && status !== 'preparing'
  const showForm = app.fields.length > 0
  const unresolved = counts.needs_review

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className={PANEL}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.3em] text-terra-400">ScholarSync Application Workspace</p>
            <h1 className="font-serif text-3xl font-bold text-ink">{internship.title}</h1>
            <p className="text-ink-700">
              {internship.company || 'Company not listed'}
              {internship.location && <span className="text-ink-400"> · {internship.location}</span>}
              <span className="text-ink-400"> · via <span className="capitalize">{internship.source}</span></span>
            </p>
          </div>
          <div className="flex items-center gap-3">
            <ApplicationStatusBadge status={status} />
            {!terminal && (
              <button
                type="button" className={BTN_GHOST} disabled={busy}
                onClick={() => { if (window.confirm('Withdraw this application? The automation browser will be closed.')) run(() => post('cancel'), 'Application withdrawn.') }}
              >
                Withdraw
              </button>
            )}
          </div>
        </div>
        <div className="mt-5">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-400">Application Progress</h2>
          <ApplicationProgress steps={app.steps} />
        </div>
      </header>

      {error && <p className="rounded-lg border border-rust-200 bg-rust-100/40 p-3 text-sm text-rust-500">{error}</p>}
      {notice && <p className="rounded-lg border border-sage-200 bg-sage-100/40 p-3 text-sm text-sage-500">{notice}</p>}

      {status === 'submitted' && (
        <div className="rounded-xl border border-sage-200 bg-sage-100/40 p-5">
          <p className="font-serif text-lg font-semibold text-sage-500">Application submitted ✓</p>
          <p className="text-sm text-ink-700">
            {app.submitted_at ? `Submitted on ${new Date(app.submitted_at).toLocaleString()}. ` : ''}
            <Link to="/applications" className="text-terra-400 hover:text-terra-500">Open Application Tracker →</Link>
          </p>
        </div>
      )}

      {status === 'withdrawn' && (
        <div className="rounded-xl border border-hairline bg-linen p-5">
          <p className="text-ink-700">This application was withdrawn.</p>
          <button type="button" className={`${BTN_GHOST} mt-3`} disabled={busy} onClick={() => run(() => post('prepare'))}>
            Reopen as draft
          </button>
        </div>
      )}

      {status === 'blocked' && (
        <div className="rounded-xl border border-rust-200 bg-rust-100/40 p-5">
          <p className="font-serif text-lg font-semibold text-rust-500">Blocked — human verification required</p>
          <p className="mt-1 text-sm text-ink">{app.error_message}</p>
          <p className="mt-1 text-xs text-ink-400">
            ScholarSync never solves or works around CAPTCHAs, logins or bot checks. Open the page yourself to apply,
            or retry if the check was temporary.
          </p>
          <button type="button" className={`${BTN_PRIMARY} mt-4`} disabled={!canStart} onClick={startAutomation}>Retry</button>
        </div>
      )}

      {status === 'failed' && (
        <div className="rounded-xl border border-rust-200 bg-rust-100/40 p-5">
          <p className="font-serif text-lg font-semibold text-rust-500">Application could not be completed.</p>
          <p className="mt-1 text-sm text-ink-700">Reason:</p>
          <p className="text-sm text-ink">{app.error_message || 'The automation stopped unexpectedly.'}</p>
          <button type="button" className={`${BTN_PRIMARY} mt-4`} disabled={!canStart} onClick={startAutomation}>
            Resume Application
          </button>
        </div>
      )}

      {/* Resume */}
      <Section title="Resume" action={
        !terminal && status !== 'preparing' && (
          <button type="button" className={BTN_GHOST} onClick={toggleResumeOptions}>Change Resume</button>
        )}>
        {resume.selected ? (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm text-ink-400">Selected resume</p>
              <p className="font-medium text-ink">{resume.name}</p>
            </div>
            <a href={`/api/applications/${appId}/resume/file/`} target="_blank" rel="noreferrer" className={BTN_GHOST}>
              View Resume
            </a>
          </div>
        ) : (
          <p className="text-sm text-rust-500">
            No resume selected. <Link to="/profile" className="underline">Upload one on your profile</Link> or set a resume folder.
          </p>
        )}
        {resumeOptions && (
          <ul className="mt-4 space-y-1 border-t border-hairline pt-3">
            {resumeOptions.length === 0 && <li className="text-sm text-ink-400">No resumes found.</li>}
            {resumeOptions.map((o) => (
              <li key={`${o.source}:${o.path}`}>
                <button type="button" onClick={() => chooseResume(o)} className="w-full rounded px-2 py-1.5 text-left text-sm text-ink-700 hover:bg-paper-2">
                  {o.name} <span className="text-xs text-ink-400">({o.source === 'profile' ? 'uploaded to profile' : 'from your folders'})</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-5 border-t border-hairline pt-4">
          <MatchScore score={app.match_score} label="Resume Match" detail={match} />
          {match?.basis === 'keywords' && (
            <p className="mt-2 text-xs text-ink-400">This listing names no specific skills, so the score is based on keyword overlap.</p>
          )}
        </div>
      </Section>

      {/* Candidate */}
      <Section title="Candidate information">
        <CandidateInformation candidate={candidate} />
        {app.auto && Object.keys(app.generated_answers || {}).length > 0 && (
          <div className="mt-4 border-t border-hairline pt-3">
            <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-400">Answers composed from your profile and resume</p>
            <ul className="space-y-1 text-sm text-ink-700">
              {Object.entries(app.generated_answers).map(([k, v]) => (
                <li key={k}><span className="text-ink-400">{k.replace('_', ' ')}:</span> {v}</li>
              ))}
            </ul>
          </div>
        )}
        {profileMissing.length > 0 && (
          <p className="mt-3 text-sm text-rust-500">Add your {profileMissing.join(' and ')} on your profile before starting.</p>
        )}
      </Section>

      {/* Questions */}
      {!terminal && (
        <Section title="Additional questions" action={
          <button type="button" className={BTN_GHOST} disabled={busy || !answersTouched} onClick={saveDraft}>Save Draft</button>}>
          <p className="mb-3 text-xs text-ink-400">
            Your own answers, used if the form asks. ScholarSync never writes these for you, and every answer is
            shown for review before anything is submitted.
          </p>
          <div className="space-y-3">
            {QUESTIONS.map(([key, label, rows]) => (
              <div key={key}>
                <label className="mb-1 block text-sm text-ink-500">{label}</label>
                <textarea
                  rows={rows}
                  value={answers[key] || ''}
                  onChange={(e) => { setAnswers((a) => ({ ...a, [key]: e.target.value })); setAnswersTouched(true) }}
                  className="w-full rounded border border-hairline bg-white px-3 py-2 text-sm text-ink"
                />
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* Automation */}
      {(status === 'preparing' || app.started_at) && !terminal && <AutomationStatus application={app} />}

      {!terminal && status !== 'preparing' && !showForm && (
        <div className={`${PANEL} flex flex-wrap items-center justify-between gap-4`}>
          <div>
            <p className="font-serif text-lg font-semibold text-ink">Ready when you are</p>
            <p className="text-sm text-ink-500">
              A visible Chrome window will open the application, fill in your details and attach your resume.
              It will <strong>not</strong> submit anything — you review first.
            </p>
          </div>
          <button type="button" className={BTN_PRIMARY} disabled={!canStart} onClick={startAutomation}>
            Start Browser Automation
          </button>
        </div>
      )}

      {/* Detected form */}
      {showForm && (
        <Section title="Application form" action={
          !terminal && status !== 'preparing' && (
            <button type="button" className={BTN_GHOST} disabled={!canStart} onClick={startAutomation}>
              Re-run Browser Automation
            </button>)}>
          <ul>{app.fields.map((f) => <DetectedField key={f.key} field={f} />)}</ul>
        </Section>
      )}

      {/* Ready / review summary */}
      {(status === 'needs_review' || status === 'ready') && (
        <div className="rounded-xl border border-terra-200 bg-terra-50/40 p-6">
          <h2 className="font-serif text-xl font-semibold text-ink">
            {status === 'ready' ? 'Application Ready' : 'Application needs your review'}
          </h2>
          <ul className="mt-2 space-y-0.5 text-sm text-ink-700">
            <li>{counts.completed} field{counts.completed === 1 ? '' : 's'} completed</li>
            <li className={unresolved ? 'text-honey-500' : ''}>
              {unresolved} field{unresolved === 1 ? '' : 's'} require{unresolved === 1 ? 's' : ''} review
            </li>
            {app.resume.uploaded && <li>Resume uploaded</li>}
          </ul>
          {!app.browser_alive && (
            <p className="mt-3 text-sm text-honey-500">
              The automation browser is closed. Run the browser automation again to re-open the form before submitting.
            </p>
          )}
          <div className="mt-4 flex flex-wrap gap-3">
            <button type="button" className={BTN_GHOST} onClick={openReview}>Review Application</button>
            <button
              type="button" className={BTN_PRIMARY}
              disabled={busy || status !== 'ready' || !app.can_submit || !!app.submit_requested_at}
              onClick={() => setConfirmSubmit(true)}
            >
              Submit Application
            </button>
          </div>
          {status === 'needs_review' && (
            <p className="mt-2 text-xs text-ink-400">Submit unlocks once every flagged field is answered and confirmed.</p>
          )}
          {app.submit_requested_at && (
            <p className="mt-3 text-sm text-ink-700">
              Submitting in the browser…{' '}
              {app.error_message && <span className="text-honey-500">{app.error_message}</span>}
              {app.error_message && (
                <button type="button" className="ml-2 text-terra-400 underline" onClick={() => run(() => post('mark-submitted'))}>
                  It went through — mark as submitted
                </button>
              )}
            </p>
          )}
        </div>
      )}

      {/* Review panel */}
      {showReview && (status === 'needs_review' || status === 'ready') && (
        <div ref={reviewRef} className={PANEL}>
          <h2 className="mb-1 font-serif text-xl font-semibold text-ink">Review Application</h2>
          <p className="mb-4 text-xs text-ink-400">
            These fields could not be answered safely. Answer them here (they are typed into the open browser),
            confirm each one, then save.
          </p>
          {reviewFields.length === 0 ? (
            <p className="text-sm text-ink-500">Nothing needs review.</p>
          ) : (
            <div className="space-y-3">
              {reviewFields.map((f) => (
                <ReviewField
                  key={f.key} field={f} value={valueOf(f)} confirmed={confirmedOf(f)}
                  onChange={(value) => setEdit(f, { value })}
                  onConfirm={(confirmed) => setEdit(f, { confirmed })}
                />
              ))}
            </div>
          )}
          <div className="mt-4 flex gap-3">
            <button type="button" className={BTN_PRIMARY} disabled={busy || reviewFields.length === 0} onClick={saveReview}>
              Save Review
            </button>
            <button type="button" className={BTN_GHOST} onClick={() => setShowReview(false)}>Close</button>
          </div>
        </div>
      )}

      {/* What was submitted */}
      {app.status === 'submitted' && Object.keys(app.submission_snapshot || {}).length > 0 && (
        <Section title="What was submitted">
          {app.confirmation_message && <p className="mb-3 text-sm text-sage-500">Confirmation: {app.confirmation_message}</p>}
          <dl className="space-y-2 text-sm">
            {Object.entries(app.submission_snapshot).map(([label, value]) => (
              <div key={label} className="flex flex-wrap gap-3 border-b border-hairline pb-2 last:border-0">
                <dt className="w-56 shrink-0 text-ink-400">{label}</dt>
                <dd className="min-w-0 flex-1 whitespace-pre-line break-words text-ink">{value}</dd>
              </div>
            ))}
          </dl>
        </Section>
      )}

      {/* Screenshots of the attempt */}
      {app.screenshots?.length > 0 && (
        <Section title="Screenshots">
          <div className="grid gap-4 sm:grid-cols-2">
            {app.screenshots.map((shot) => (
              <a key={shot.id} href={shot.url} target="_blank" rel="noreferrer" className="block rounded-lg border border-hairline p-2 hover:border-terra-400/60">
                <img src={shot.url} alt={`${shot.stage} (attempt ${shot.attempt})`} className="w-full rounded" loading="lazy" />
                <span className="mt-1 block text-xs text-ink-400">{shot.stage.replace('_', ' ')} · attempt {shot.attempt}</span>
              </a>
            ))}
          </div>
        </Section>
      )}

      {/* Activity log */}
      <Section title="Activity log">
        <ApplicationTimeline logs={app.logs} />
      </Section>

      {/* Final approval */}
      {confirmSubmit && (
        <div className="fixed inset-0 z-20 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-md rounded-xl border border-hairline bg-linen p-6 shadow-xl">
            <h2 className="font-serif text-xl font-semibold text-ink">Submit this application?</h2>
            <p className="mt-2 text-sm text-ink-700">
              ScholarSync will press the submit button on <span className="capitalize">{internship.source}</span> for
              “{internship.title}”. This cannot be undone from here.
            </p>
            <label className="mt-4 flex items-start gap-2 text-sm text-ink-700">
              <input type="checkbox" className="mt-1" checked={approved} onChange={(e) => setApproved(e.target.checked)} />
              I have reviewed the application in the browser and approve submitting it.
            </label>
            <div className="mt-5 flex justify-end gap-3">
              <button type="button" className={BTN_GHOST} onClick={() => { setConfirmSubmit(false); setApproved(false) }}>Not yet</button>
              <button type="button" className={BTN_PRIMARY} disabled={!approved || busy} onClick={submit}>Submit Application</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
