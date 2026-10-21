import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { formatDate } from '../utils/applications'
import CandidateInformation from './CandidateInformation'
import { ApplyButton } from './InternshipCard'
import MatchScore from './MatchScore'

// Modal with the full internship, the backend match breakdown, and the
// candidate data that would be used to apply.
export default function InternshipDetails({ internshipId, onClose }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    api.get(`/internships/${internshipId}/`)
      .then((d) => { if (!cancelled) setData(d) })
      .catch((e) => { if (!cancelled) setError(e.message) })
    return () => { cancelled = true }
  }, [internshipId])

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-20 flex items-start justify-center overflow-y-auto bg-black/60 p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
    >
      <div
        className="my-8 w-full max-w-3xl rounded-xl border border-hairline bg-linen p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        {error && <p className="text-rust-500">Could not load this internship: {error}</p>}
        {!data && !error && <p className="text-ink-500">Loading…</p>}
        {data && (
          <>
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="font-serif text-2xl font-bold text-ink">{data.title}</h2>
                <p className="text-ink-700">{data.company || 'Company not listed'}</p>
              </div>
              <button type="button" onClick={onClose} className="text-ink-400 hover:text-terra-400" aria-label="Close">✕</button>
            </div>

            <dl className="mt-4 grid gap-x-8 gap-y-1 text-sm sm:grid-cols-2">
              {[
                ['Location', [data.location, data.work_mode].filter(Boolean).join(' / ')],
                ['Stipend', data.stipend],
                ['Duration', data.duration],
                ['Source', data.source],
                ['Posted', formatDate(data.posted_at)],
                ['Deadline', formatDate(data.deadline)],
              ].map(([k, v]) => (
                <div key={k} className="flex gap-3">
                  <dt className="w-24 shrink-0 text-ink-400">{k}</dt>
                  <dd className={`${v ? 'text-ink' : 'text-ink-400'}`}>{v || '—'}</dd>
                </div>
              ))}
            </dl>

            <section className="mt-5">
              <h3 className="mb-1 text-sm font-semibold text-ink-700">Description</h3>
              <p className="whitespace-pre-line text-sm text-ink-500">{data.description || 'No description provided.'}</p>
              {data.eligibility && <p className="mt-2 text-sm text-ink-500">Eligibility: {data.eligibility}</p>}
              <p className="mt-2 break-all text-xs text-ink-400">Application URL: {data.application_url}</p>
            </section>

            <section className="mt-5">
              <h3 className="mb-2 text-sm font-semibold text-ink-700">Required skills</h3>
              <p className="text-sm text-ink-700">{data.skills.length ? data.skills.join(' • ') : 'Not listed'}</p>
            </section>

            <section className="mt-5 rounded-lg border border-hairline bg-paper-2 p-4">
              <MatchScore score={data.match.score} label="Resume Match" detail={data.match} />
            </section>

            <section className="mt-5">
              <h3 className="mb-2 text-sm font-semibold text-ink-700">Candidate information</h3>
              <CandidateInformation candidate={data.candidate} />
            </section>

            <div className="mt-6 flex justify-end">
              <ApplyButton internshipId={data.id} application={data.application} />
            </div>
          </>
        )}
      </div>
    </div>
  )
}
