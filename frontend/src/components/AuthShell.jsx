export default function AuthShell({ title, subtitle, children }) {
  return (
    <div className="mx-auto mt-4 grid max-w-4xl overflow-hidden rounded-2xl border border-hairline bg-linen shadow-[0_24px_60px_-24px_rgba(0,0,0,0.8)] md:grid-cols-2">
      {/* Decorative brand panel (hidden on small screens) */}
      <div className="relative hidden flex-col justify-between overflow-hidden bg-linear-to-br from-terra-100/60 via-paper-2 to-paper p-10 md:flex">
        <span
          aria-hidden
          className="pointer-events-none absolute -right-8 -top-12 select-none font-serif text-[12rem] leading-none text-terra-400/[0.08]"
        >
          S
        </span>
        <div>
          <p className="font-serif text-2xl font-bold text-terra-400">ScholarSync</p>
          <p className="mt-1 text-[11px] uppercase tracking-[0.3em] text-ink-500">
            The Scholar&rsquo;s Ledger
          </p>
        </div>
        <blockquote className="relative">
          <span className="font-serif text-5xl leading-none text-terra-400">“</span>
          <p className="font-serif text-lg italic leading-relaxed text-ink-700">
            Every scholarship found, every deadline remembered — so ambition has only one job
            left: to aim.
          </p>
        </blockquote>
        <div className="flex items-center gap-2 text-terra-400/70">
          <span className="h-px w-8 bg-terra-400/50" />
          <span className="text-xs">✦ collected automatically by RPA bots</span>
        </div>
      </div>

      {/* Form panel */}
      <div className="p-8 md:p-10">
        <p className="mb-6 font-serif text-2xl font-bold text-terra-400 md:hidden">ScholarSync</p>
        <h1 className="font-serif text-2xl font-bold text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-500">{subtitle}</p>}
        <div className="mt-6">{children}</div>
      </div>
    </div>
  )
}
