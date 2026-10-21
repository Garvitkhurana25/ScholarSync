import { STATUS_META } from '../utils/applications'

export default function ApplicationStatusBadge({ status, queued = false }) {
  if (queued && status === 'draft') status = 'queued'
  const meta = STATUS_META[status] || STATUS_META.draft
  return (
    <span className={`inline-block rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-wide ${meta.cls}`}>
      {meta.label}
    </span>
  )
}
