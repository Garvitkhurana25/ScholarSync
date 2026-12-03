import { useEffect, useState } from 'react'
import { api } from '../api/client'

const BTN =
  'rounded-md px-4 py-2 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-50'

// Asks the admin which format (Excel or PDF) and which data sets to export, then
// downloads the file. Sensitive data is never part of the export (server side).
export default function AdminExportDialog({ onClose }) {
  const [options, setOptions] = useState(null)
  const [format, setFormat] = useState('')          // no default: the admin must choose
  const [sections, setSections] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [done, setDone] = useState(null)

  useEffect(() => {
    let cancelled = false
    api.get('/admin/export/?options=1')
      .then((data) => {
        if (cancelled) return
        setOptions(data)
        setSections(data.sections.map((s) => s.id))   // everything ticked by default
      })
      .catch((e) => { if (!cancelled) setError(e.message) })
    return () => { cancelled = true }
  }, [])

  const toggle = (id) => setSections((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))

  const download = async () => {
    setBusy(true)
    setError(null)
    setDone(null)
    try {
      const res = await fetch(`/api/admin/export/?fmt=${format}&sections=${sections.join(',')}`, { credentials: 'include' })
      if (!res.ok) {
        const body = await res.json().catch(() => null)
        throw new Error(body?.error || `Export failed (${res.status})`)
      }
      const blob = await res.blob()
      const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') || '')?.[1]
        || `scholarsync_export.${format}`
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = name
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
      setDone(name)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-20 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Export data">
      <div className="w-full max-w-lg rounded-xl border border-hairline bg-linen p-6 shadow-xl">
        <div className="flex items-start justify-between gap-4">
          <h2 className="font-serif text-xl font-semibold text-ink">Export data</h2>
          <button type="button" onClick={onClose} className="text-ink-400 hover:text-terra-400" aria-label="Close">✕</button>
        </div>

        {error && <p role="alert" className="mt-3 rounded border border-rust-200 bg-rust-100/40 p-2 text-sm text-rust-500">{error}</p>}
        {done && <p className="mt-3 rounded border border-sage-200 bg-sage-100/40 p-2 text-sm text-sage-500">Downloaded {done}</p>}

        {!options && !error && <p className="mt-4 text-sm text-ink-500">Loading…</p>}
        {options && (
          <>
            <fieldset className="mt-4">
              <legend className="mb-2 text-sm font-medium text-ink">Which format do you want?</legend>
              <div className="flex gap-3">
                {options.formats.map((f) => (
                  <label
                    key={f.id}
                    className={`flex flex-1 cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-sm ${format === f.id ? 'border-terra-400 bg-terra-100/40 text-ink' : 'border-hairline text-ink-700'}`}
                  >
                    <input type="radio" name="export-format" value={f.id} checked={format === f.id} onChange={() => setFormat(f.id)} />
                    {f.label}
                  </label>
                ))}
              </div>
            </fieldset>

            <fieldset className="mt-4">
              <legend className="mb-2 text-sm font-medium text-ink">Data to include</legend>
              <ul className="space-y-2">
                {options.sections.map((s) => (
                  <li key={s.id}>
                    <label className="flex items-start gap-2 text-sm">
                      <input type="checkbox" className="mt-1" checked={sections.includes(s.id)} onChange={() => toggle(s.id)} />
                      <span>
                        <span className="block text-ink">{s.label}</span>
                        <span className="block text-xs text-ink-400">{s.description}</span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            </fieldset>

            <p className="mt-4 text-xs text-ink-400">
              Passwords, tokens, resumes, candidate contact details, form answers and long descriptions are never exported.
            </p>
          </>
        )}

        <div className="mt-5 flex justify-end gap-3">
          <button type="button" onClick={onClose} className={`${BTN} border border-hairline text-ink-700`}>Close</button>
          <button
            type="button"
            disabled={!options || !format || sections.length === 0 || busy}
            onClick={download}
            className={`${BTN} bg-linear-to-r from-terra-600 to-terra-500 text-paper`}
          >
            {busy ? 'Exporting…' : 'Export'}
          </button>
        </div>
      </div>
    </div>
  )
}
