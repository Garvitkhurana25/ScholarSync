const DOT = {
  done: 'bg-sage-500 border-sage-500 text-paper',
  current: 'border-terra-400 bg-terra-100 text-terra-400',
  pending: 'border-hairline bg-paper-2 text-ink-400',
}

export default function ApplicationProgress({ steps = [] }) {
  return (
    <ol className="flex flex-wrap gap-x-6 gap-y-2" aria-label="Application progress">
      {steps.map((step) => (
        <li key={step.key} className="flex items-center gap-2 text-sm">
          <span className={`flex h-5 w-5 items-center justify-center rounded-full border text-[11px] ${DOT[step.state]}`}>
            {step.state === 'done' ? '✓' : step.state === 'current' ? '●' : ''}
          </span>
          <span className={step.state === 'pending' ? 'text-ink-400' : 'text-ink-700'}>{step.label}</span>
        </li>
      ))}
    </ol>
  )
}
