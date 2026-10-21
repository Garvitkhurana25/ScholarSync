const TRUTHY = ['yes', 'true', 'checked', 'on', '1', 'y']

// A field the bot would not guess. The student answers it and confirms.
export default function ReviewField({ field, value, confirmed, onChange, onConfirm }) {
  const isChoice = field.options?.length > 0 && ['select', 'radio'].includes(field.field_type)
  const isCheckbox = field.field_type === 'checkbox'
  const isLong = field.field_type === 'textarea'
  const box = 'w-full rounded border border-hairline bg-white px-3 py-2 text-sm text-ink'

  return (
    <div className={`rounded-lg border p-4 ${confirmed ? 'border-sage-200 bg-sage-100/30' : 'border-honey-200 bg-honey-100/30'}`}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium text-ink">
          {field.label || field.field_name}
          {field.required && <span className="text-rust-500"> *</span>}
        </span>
        <span className="text-[11px] text-honey-500">{field.review_reason || 'Needs Review'}</span>
      </div>

      {isCheckbox ? (
        <label className="flex items-center gap-2 text-sm text-ink-700">
          <input
            type="checkbox"
            checked={TRUTHY.includes(String(value).toLowerCase())}
            onChange={(e) => onChange(e.target.checked ? 'yes' : '')}
          />
          Tick this box in the form
        </label>
      ) : isChoice ? (
        <select value={value} onChange={(e) => onChange(e.target.value)} className={box}>
          <option value="">— choose —</option>
          {field.options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : isLong ? (
        <textarea rows={4} value={value} onChange={(e) => onChange(e.target.value)} className={box} />
      ) : (
        <input type="text" value={value} onChange={(e) => onChange(e.target.value)} className={box} />
      )}

      <label className="mt-3 flex items-center gap-2 text-xs text-ink-500">
        <input type="checkbox" checked={confirmed} onChange={(e) => onConfirm(e.target.checked)} />
        {value ? 'I confirm this answer' : 'Leave this blank on purpose'}
      </label>
    </div>
  )
}
