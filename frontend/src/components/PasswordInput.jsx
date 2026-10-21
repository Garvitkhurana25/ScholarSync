import { useState } from 'react'

export default function PasswordInput({ label, value, onChange, ...props }) {
  const [visible, setVisible] = useState(false)

  return (
    <div>
      <label className="block text-sm text-ink-500 mb-1">{label}</label>
      <div className="relative">
        <input
          type={visible ? 'text' : 'password'}
          value={value}
          onChange={onChange}
          className="w-full bg-white border border-hairline rounded px-3 py-2 text-ink pr-12 transition focus:border-terra-400"
          {...props}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          className="absolute inset-y-0 right-0 pr-3 flex items-center text-xs font-medium text-ink-500 hover:text-terra-600"
          tabIndex={-1}
          aria-label={visible ? 'Hide password' : 'Show password'}
        >
          {visible ? 'Hide' : 'Show'}
        </button>
      </div>
    </div>
  )
}
