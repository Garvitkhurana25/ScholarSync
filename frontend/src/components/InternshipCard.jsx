import { Link } from 'react-router-dom'
import ApplicationStatusBadge from './ApplicationStatusBadge'
import MatchScore from './MatchScore'

import { formatDate } from '../utils/applications'

const PRIMARY =
  'rounded-md bg-linear-to-r from-terra-600 to-terra-500 px-4 py-2 text-sm font-semibold text-paper transition hover:from-terra-500 hover:to-terra-400'

export function ApplyButton({ internshipId, application }) {
  const to = `/applications/new/${internshipId}`
  if (application?.status === 'submitted') {
    return (
      <Link to={to} className="rounded-md border border-sage-200 bg-sage-100 px-4 py-2 text-sm font-semibold text-sage-500">
        Already Applied
      </Link>
    )
  }
  return (
    <Link to={to} className={PRIMARY}>
      {application ? 'Continue Application' : 'Apply with ScholarSync'}
    </Link>
  )
}

export default function InternshipCard({ item, onDetails }) {
  const place = [item.location, item.work_mode].filter(Boolean).join(' / ')
  const meta = [
    item.stipend && `Stipend: ${item.stipend}`,
    item.duration && `Duration: ${item.duration}`,
  ].filter(Boolean)

  return (
    <article className="flex flex-col overflow-hidden rounded-xl border border-hairline bg-linen shadow-sm transition hover:border-terra-400/50">
      <div aria-hidden className="h-1 w-full bg-linear-to-r from-transparent via-terra-500 to-transparent opacity-60" />
      <div className="flex flex-1 flex-col p-5">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <MatchScore score={item.match.score} compact />
          {item.application && <ApplicationStatusBadge status={item.application.status} />}
        </div>
        <h2 className="font-serif text-xl font-bold leading-snug text-ink">{item.title}</h2>
        <p className="text-sm text-ink-700">{item.company || 'Company not listed'}</p>
        {place && <p className="mt-1 text-sm text-ink-500">{place}</p>}
        {meta.length > 0 && <p className="mt-1 text-xs text-ink-400">{meta.join(' · ')}</p>}

        {item.skills.length > 0 && (
          <div className="mt-3">
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-ink-400">Skills</p>
            <p className="text-sm text-ink-700">{item.skills.join(' • ')}</p>
          </div>
        )}

        <p className="mt-3 text-xs text-ink-400">
          Source: <span className="capitalize">{item.source || 'unknown'}</span>
          {item.posted_at && <> · Posted {formatDate(item.posted_at)}</>}
          {item.deadline && <> · Apply by {formatDate(item.deadline)}</>}
        </p>

        <div className="mt-auto flex flex-wrap items-center gap-3 pt-4">
          <button
            type="button"
            onClick={() => onDetails(item)}
            className="rounded-md border border-hairline px-3 py-2 text-sm text-ink-700 transition hover:border-terra-400/60"
          >
            View Details
          </button>
          <ApplyButton internshipId={item.id} application={item.application} />
        </div>
      </div>
    </article>
  )
}
