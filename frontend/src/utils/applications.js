// Shared constants / helpers for the internship application pages.

export const STATUS_META = {
  draft: { label: 'Draft', cls: 'border-hairline bg-paper-2 text-ink-500' },
  preparing: { label: 'Running', cls: 'border-terra-200 bg-terra-100 text-terra-400' },
  needs_review: { label: 'Needs Review', cls: 'border-honey-200 bg-honey-100 text-honey-500' },
  ready: { label: 'Ready', cls: 'border-sage-200 bg-sage-100 text-sage-500' },
  submitted: { label: 'Submitted', cls: 'border-sage-500/60 bg-sage-200 text-sage-500' },
  failed: { label: 'Failed', cls: 'border-rust-200 bg-rust-100 text-rust-500' },
  blocked: { label: 'Blocked', cls: 'border-rust-200 bg-rust-100 text-rust-500' },
  queued: { label: 'Queued', cls: 'border-terra-200 bg-terra-50 text-terra-400' },
  withdrawn: { label: 'Withdrawn', cls: 'border-hairline bg-paper-2 text-ink-400' },
}

export const STATUS_ORDER = ['draft', 'preparing', 'needs_review', 'ready', 'submitted', 'failed', 'blocked', 'withdrawn']

// A draft that is waiting in the one-click queue shows as "Queued".
export const effectiveStatus = (app) => (app?.queued && app.status === 'draft' ? 'queued' : app?.status)

export function formatDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString([], { day: '2-digit', month: 'short', year: 'numeric' })
}
