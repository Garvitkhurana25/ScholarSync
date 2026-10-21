// One row of the detected application form (read-only view).
const TYPE_LABEL = {
  email: 'email', tel: 'phone', file: 'file', textarea: 'long text',
  select: 'dropdown', radio: 'choice', checkbox: 'checkbox',
}

export default function DetectedField({ field }) {
  const value = field.effective_value
  const state = field.needs_attention
    ? { text: 'Needs Review', cls: 'border-honey-200 bg-honey-100 text-honey-500' }
    : field.filled || (field.reviewed && value)
      ? { text: field.field_type === 'file' ? 'Uploaded' : 'Filled', cls: 'border-sage-200 bg-sage-100 text-sage-500' }
      : { text: 'Skipped', cls: 'border-hairline bg-paper-2 text-ink-400' }

  return (
    <li className="flex flex-wrap items-start gap-x-4 gap-y-1 border-b border-hairline py-2.5 last:border-0">
      <div className="w-44 shrink-0">
        <p className="text-sm text-ink-700">
          {field.label || field.field_name}
          {field.required && <span className="text-rust-500"> *</span>}
        </p>
        <p className="text-[11px] text-ink-400">
          {TYPE_LABEL[field.field_type] || field.field_type}
          {field.mapped_to ? ` · ${field.mapped_to}` : ''}
        </p>
      </div>
      <p className="min-w-0 flex-1 break-words text-sm text-ink">
        {field.field_type === 'file' && field.filled
          ? '✓ Resume uploaded'
          : value || <span className="text-ink-400">—</span>}
      </p>
      <span className="text-[11px] text-ink-400" title="Mapping confidence">
        {Math.round(field.confidence * 100)}%
      </span>
      <span className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${state.cls}`}>{state.text}</span>
    </li>
  )
}
