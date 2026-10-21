export default function OpportunityCard({ item, matched }) {
  return (
    <article className="group relative flex flex-col overflow-hidden rounded-xl border border-hairline bg-linen shadow-sm transition duration-200 hover:-translate-y-1 hover:border-terra-400/50 hover:shadow-[0_16px_32px_-16px_rgba(0,0,0,0.75)]">
      {/* gold top accent */}
      <div
        aria-hidden
        className="h-1 w-full bg-linear-to-r from-transparent via-terra-500 to-transparent opacity-60"
      />
      <div className="flex flex-1 flex-col p-6">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <span className="inline-block rounded-full border border-terra-400/40 bg-terra-100 px-3 py-1 text-[11px] font-semibold uppercase tracking-wide text-terra-400">
            {item.opportunity_type}
          </span>
          {matched && (
            <span className="inline-block rounded-full bg-sage-100 px-3 py-1 text-[11px] font-semibold text-sage-500">
              ★ Matched
            </span>
          )}
        </div>
        <h2 className="mb-2 font-serif text-xl font-bold leading-snug text-ink">{item.title}</h2>
        <p className="mb-5 line-clamp-3 text-sm leading-relaxed text-ink-500">{item.description}</p>
        <div className="mt-auto flex items-center justify-between gap-3 border-t border-hairline pt-4">
          <span className="text-xs text-ink-400">
            {item.deadline ? <>Deadline · {item.deadline}</> : item.source}
          </span>
          <a
            href={item.application_link}
            className="rounded-md bg-linear-to-r from-terra-600 to-terra-500 px-4 py-2 text-sm font-semibold text-paper transition hover:from-terra-500 hover:to-terra-400"
          >
            Apply →
          </a>
        </div>
      </div>
    </article>
  )
}
