import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import AdminExportDialog from '../components/AdminExportDialog'

const TABS = ['Overview', 'Bot Runs', 'Applications', 'Opportunities', 'Users', 'Notifications', 'Settings']
const SOURCES = ['internshala', 'freshersnow', 'indeed', 'linkedin', 'hellointern', 'naukri']

function StatCard({ label, value }) {
  return (
    <div className="bg-linen p-4 rounded-lg border border-hairline shadow-sm">
      <div className="text-2xl font-bold text-terra-600">{value}</div>
      <div className="text-xs text-ink-500 mt-1">{label}</div>
    </div>
  )
}

function Overview({ stats }) {
  if (!stats) return <p className="text-ink-500">Loading stats...</p>
  const bySource = stats.opportunities_by_source || {}
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard label="Opportunities" value={stats.opportunities_total} />
        <StatCard label="Active" value={stats.opportunities_active} />
        <StatCard label="Active students" value={stats.students_active} />
        <StatCard label="Unread alerts" value={stats.notifications_unread} />
        <StatCard label="Users" value={stats.users_total} />
        <StatCard label="Notifications" value={stats.notifications_total} />
        <StatCard label="Emails not sent" value={stats.notifications_email_not_sent} />
      </div>
      <div className="bg-linen p-4 rounded-lg border border-hairline shadow-sm">
        <h3 className="font-semibold mb-2">By source</h3>
        <div className="flex flex-wrap gap-2">
          {Object.entries(bySource).map(([s, n]) => (
            <span key={s} className="px-2 py-1 text-xs bg-terra-100 text-terra-600 rounded">
              {s || '(blank)'}: {n}
            </span>
          ))}
        </div>
      </div>
      <BotRunsTable runs={stats.recent_bot_runs} compact />
    </div>
  )
}

function BotRunsTable({ runs, compact }) {
  if (!runs) return <p className="text-ink-500">Loading...</p>
  if (!runs.length) return <p className="text-ink-500">No bot runs recorded yet.</p>
  return (
    <div className="overflow-x-auto bg-linen rounded-lg border border-hairline shadow-sm">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-ink-500 border-b border-hairline">
            <th className="p-3">Source</th>
            <th className="p-3">Status</th>
            <th className="p-3">Found</th>
            <th className="p-3">Saved</th>
            <th className="p-3">Dup</th>
            <th className="p-3">Err</th>
            {!compact && <th className="p-3">Started</th>}
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id} className="border-b border-hairline">
              <td className="p-3">{r.source}</td>
              <td className="p-3">
                <span className={`px-2 py-0.5 rounded text-xs ${
                  r.status === 'success' ? 'bg-sage-100 text-sage-600'
                    : r.status === 'running' ? 'bg-terra-100 text-terra-600'
                    : 'bg-rust-100 text-rust-500'}`}>
                  {r.status}
                </span>
              </td>
              <td className="p-3">{r.records_found}</td>
              <td className="p-3">{r.records_saved}</td>
              <td className="p-3">{r.duplicates_skipped}</td>
              <td className="p-3">{r.errors}</td>
              {!compact && <td className="p-3 text-ink-500">{r.started_at}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ApplicationsTab() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [detail, setDetail] = useState(null)

  useEffect(() => {
    api.get('/admin/applications/').then(setData).catch((e) => setError(e.message))
  }, [])

  const openLogs = (id) => api.get(`/admin/applications/${id}/logs/`).then(setDetail).catch((e) => setError(e.message))

  if (error) return <p className="text-rust-500">{error}</p>
  if (!data) return <p className="text-ink-500">Loading...</p>

  const topSources = Object.entries(data.by_source)
  const max = Math.max(1, ...topSources.map(([, n]) => n))

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 md:grid-cols-6 gap-4">
        <StatCard label="Total Applications" value={data.total} />
        <StatCard label="Submitted" value={data.submitted} />
        <StatCard label="Needs Review" value={data.needs_review} />
        <StatCard label="Failed" value={data.failed} />
        <StatCard label="Blocked (CAPTCHA/login)" value={data.by_status?.blocked || 0} />
        <StatCard label="In Progress" value={data.in_progress} />
      </div>

      <div className="bg-linen p-4 rounded-lg border border-hairline shadow-sm">
        <h3 className="font-semibold mb-3">Top Application Sources</h3>
        {topSources.length === 0 ? <p className="text-ink-500 text-sm">No applications yet.</p> : (
          <ul className="space-y-2">
            {topSources.map(([source, n]) => (
              <li key={source} className="flex items-center gap-3 text-sm">
                <span className="w-28 capitalize">{source || '(unknown)'}</span>
                <span className="h-2 rounded bg-terra-500" style={{ width: `${(n / max) * 60}%` }} />
                <span className="text-ink-500">{n}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="bg-linen rounded-lg border border-hairline shadow-sm overflow-x-auto">
        <h3 className="font-semibold p-4 pb-2">Recent applications</h3>
        <p className="px-4 pb-2 text-xs text-ink-400">Candidate details are hidden; only statuses and the activity log are shown.</p>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-ink-500 border-b border-hairline">
              <th className="p-3">Student</th><th className="p-3">Internship</th><th className="p-3">Source</th>
              <th className="p-3">Status</th><th className="p-3">Error</th><th className="p-3" />
            </tr>
          </thead>
          <tbody>
            {data.recent.map((a) => (
              <tr key={a.id} className="border-b border-hairline">
                <td className="p-3">{a.student}</td>
                <td className="p-3">{a.internship}</td>
                <td className="p-3 capitalize">{a.source}</td>
                <td className="p-3">{a.status}</td>
                <td className="p-3 text-rust-500">{a.error_message}</td>
                <td className="p-3"><button className="text-terra-400 underline" onClick={() => openLogs(a.id)}>Log</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {detail && (
        <div className="bg-linen p-4 rounded-lg border border-hairline shadow-sm">
          <div className="flex justify-between">
            <h3 className="font-semibold">Application #{detail.id} — {detail.internship} ({detail.status})</h3>
            <button className="text-ink-400" onClick={() => setDetail(null)}>Close</button>
          </div>
          {detail.error_message && <p className="text-rust-500 text-sm mt-1">{detail.error_message}</p>}
          <ol className="mt-3 font-mono text-xs space-y-1">
            {detail.logs.map((l, i) => (
              <li key={i}><span className="text-ink-400">{new Date(l.created_at).toLocaleTimeString([], { hour12: false })}</span> {l.message}</li>
            ))}
          </ol>
          <h4 className="font-semibold mt-4 mb-1 text-sm">Detected fields (values hidden)</h4>
          <ul className="text-xs space-y-0.5">
            {detail.fields.map((f, i) => (
              <li key={i}>{f.label || '(unlabelled)'} → {f.mapped_to || 'unmapped'} ({Math.round(f.confidence * 100)}%){f.requires_review ? ' · review' : ''}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function BotRunsTab() {
  const [runs, setRuns] = useState(null)
  const [running, setRunning] = useState(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(() => {
    api.get('/admin/bot-runs/').then(setRuns).catch((e) => setError(e.message))
  }, [])
  useEffect(load, [load])

  const run = async (sources) => {
    setRunning(sources.join(','))
    setMessage('')
    setError('')
    try {
      const res = await api.post('/admin/bots/run/', { sources })
      const failed = res.results.filter((r) => r.returncode !== 0)
      setMessage(failed.length
        ? `${failed.map((f) => f.source).join(', ')} failed`
        : `${res.results.length} suite(s) finished OK`)
      load()
    } catch (e) {
      setError(e.message)
    } finally {
      setRunning(null)
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="font-semibold mb-2">Trigger a scrape</h2>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => run(SOURCES)}
            disabled={!!running}
            className="px-3 py-1.5 rounded text-sm bg-terra-500 hover:bg-terra-600 text-paper disabled:opacity-50"
          >
            Run all sources
          </button>
          {SOURCES.map((s) => (
            <button
              key={s}
              onClick={() => run([s])}
              disabled={!!running}
              className="px-3 py-1.5 rounded text-sm bg-paper-2 hover:bg-terra-100 text-ink border border-hairline disabled:opacity-50"
            >
              {s}
            </button>
          ))}
        </div>
        {running && <p className="text-terra-600 text-sm mt-2">Running {running} (can take a minute)…</p>}
        {message && <p className="text-sage-600 text-sm mt-2">{message}</p>}
        {error && <p className="text-rust-500 text-sm mt-2">{error}</p>}
      </div>
      <BotRunsTable runs={runs} />
    </div>
  )
}

function OpportunitiesTab() {
  const [rows, setRows] = useState(null)
  const [filters, setFilters] = useState({ type: '', source: '', status: '', q: '' })
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback((extra = {}) => {
    const params = new URLSearchParams()
    Object.entries({ ...filters, ...extra }).forEach(([k, v]) => {
      if (v) params.set(k, v)
    })
    api.get(`/admin/opportunities/?${params.toString()}`)
      .then(setRows)
      .catch((e) => setError(e.message))
  }, [filters])

  useEffect(() => { load() }, [load])

  const setField = (field) => (e) => {
    const value = e.target.value
    setRows(null)
    setFilters((f) => ({ ...f, [field]: value }))
    load({ [field]: value })
  }

  const toggle = async (row, key) => {
    setBusy(true)
    try {
      await api.patch(`/admin/opportunities/${row.id}/`, { [key]: !row[key] })
      load()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const verify = async () => {
    setBusy(true)
    try {
      const res = await api.post('/admin/verify-links/')
      setMessage(`Link check complete: ${res.expired} expired.`)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 items-end">
        <input value={filters.q} onChange={setField('q')} placeholder="Search title/link…"
          className="bg-white border border-hairline rounded px-3 py-1.5 text-sm" />
        <select value={filters.type} onChange={setField('type')} className="bg-white border border-hairline rounded px-3 py-1.5 text-sm">
          <option value="">All types</option><option>Scholarship</option><option>Internship</option>
        </select>
        <select value={filters.source} onChange={setField('source')} className="bg-white border border-hairline rounded px-3 py-1.5 text-sm">
          <option value="">All sources</option>
          {SOURCES.map((s) => <option key={s}>{s}</option>)}
        </select>
        <select value={filters.status} onChange={setField('status')} className="bg-white border border-hairline rounded px-3 py-1.5 text-sm">
          <option value="">All statuses</option><option>active</option><option>expired</option><option>pending</option>
        </select>
        <button onClick={verify} disabled={busy} className="px-3 py-1.5 rounded text-sm bg-paper-2 hover:bg-terra-100 text-ink border border-hairline">
          Verify links
        </button>
      </div>
      {message && <p className="text-sage-600 text-sm">{message}</p>}
      {error && <p className="text-rust-500 text-sm">{error}</p>}
      {rows === null ? <p className="text-ink-500">Loading…</p> : (
        <div className="overflow-x-auto bg-linen rounded-lg border border-hairline shadow-sm">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-ink-500 border-b border-hairline">
                <th className="p-3">Title</th>
                <th className="p-3">Type</th>
                <th className="p-3">Source</th>
                <th className="p-3">Status</th>
                <th className="p-3">Active</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((o) => (
                <tr key={o.id} className="border-b border-hairline">
                  <td className="p-3 max-w-md">
                    <a href={o.application_link} target="_blank" rel="noreferrer" className="text-terra-600 hover:underline">
                      {o.title}
                    </a>
                  </td>
                  <td className="p-3">{o.opportunity_type}</td>
                  <td className="p-3">{o.source}</td>
                  <td className="p-3">{o.status}</td>
                  <td className="p-3">
                    <button
                      onClick={() => toggle(o, 'is_active')}
                      disabled={busy}
                      className={`px-2 py-0.5 rounded text-xs ${o.is_active ? 'bg-sage-100 text-sage-600' : 'bg-paper-2 text-ink-500 border border-hairline'}`}
                    >
                      {o.is_active ? 'Active' : 'Hidden'}
                    </button>
                  </td>
                </tr>
              ))}
              {!rows.length && <tr><td className="p-3 text-ink-400">No opportunities match.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function UsersTab() {
  const [users, setUsers] = useState(null)
  const [emails, setEmails] = useState({})
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const load = useCallback(() => {
    api.get('/admin/users/').then((list) => {
      setUsers(list)
      setEmails(Object.fromEntries(list.map((u) => [u.id, u.email || ''])))
    }).catch((e) => setError(e.message))
  }, [])
  useEffect(load, [load])

  const toggle = async (u) => {
    try {
      await api.patch(`/admin/users/${u.id}/`, { is_active: !u.is_active })
      load()
    } catch (e) {
      setError(e.message)
    }
  }

  const saveEmail = async (u) => {
    const next = (emails[u.id] || '').trim()
    if (next === (u.email || '')) return
    try {
      const saved = await api.patch(`/admin/users/${u.id}/`, { email: next })
      setMessage(`Email updated for ${saved.username}.`)
      load()
    } catch (e) {
      setError(e.message)
      load()
    }
  }

  if (!users) return <p className="text-ink-500">Loading users…</p>
  return (
    <div className="space-y-4">
      {message && <p className="text-sage-600 text-sm">{message}</p>}
      {error && <p className="text-rust-500 text-sm">{error}</p>}
      <div className="overflow-x-auto bg-linen rounded-lg border border-hairline shadow-sm">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-ink-500 border-b border-hairline">
              <th className="p-3">Username</th><th className="p-3">Email</th>
              <th className="p-3">Staff</th><th className="p-3">Joined</th><th className="p-3">Active</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="border-b border-hairline">
                <td className="p-3">{u.username}</td>
                <td className="p-3">
                  <input
                    value={emails[u.id] ?? ''}
                    onChange={(e) => setEmails((m) => ({ ...m, [u.id]: e.target.value }))}
                    onBlur={() => saveEmail(u)}
                    onKeyDown={(e) => e.key === 'Enter' && e.target.blur()}
                    disabled={u.is_superuser}
                    placeholder={u.is_superuser ? 'locked' : '—'}
                    className="bg-white border border-hairline rounded px-2 py-1 text-sm w-56 disabled:opacity-50"
                  />
                </td>
                <td className="p-3">{u.is_staff ? '✓' : ''}</td>
                <td className="p-3 text-ink-500">{u.date_joined?.slice(0, 10)}</td>
                <td className="p-3">
                  <button
                    onClick={() => toggle(u)}
                    disabled={u.is_superuser}
                    className={`px-2 py-0.5 rounded text-xs ${u.is_active ? 'bg-sage-100 text-sage-600' : 'bg-paper-2 text-ink-500 border border-hairline'}`}
                  >
                    {u.is_active ? 'Active' : 'Disabled'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-ink-400 text-xs">Tip: edit an email and press Enter / click away to save. Superuser (admin) accounts are locked.</p>
    </div>
  )
}

function NotificationsTab() {
  const [rows, setRows] = useState(null)
  const [filter, setFilter] = useState('')
  const [error, setError] = useState('')

  const load = useCallback((es) => {
    api.get(`/admin/notifications/${es ? `?email_sent=${es}` : ''}`)
      .then(setRows)
      .catch((e) => setError(e.message))
  }, [])
  useEffect(() => { load(filter) }, [load, filter])

  const changeFilter = (e) => { setRows(null); setFilter(e.target.value) }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <select value={filter} onChange={changeFilter}
          className="bg-white border border-hairline rounded px-3 py-1.5 text-sm">
          <option value="">All emails</option>
          <option value="1">Email sent</option>
          <option value="0">Email not sent</option>
        </select>
        {error && <p className="text-rust-500 text-sm">{error}</p>}
      </div>
      {rows === null ? <p className="text-ink-500">Loading…</p> : (
        <div className="overflow-x-auto bg-linen rounded-lg border border-hairline shadow-sm">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-ink-500 border-b border-hairline">
                <th className="p-3">Student</th><th className="p-3">Email</th>
                <th className="p-3">Opportunity</th><th className="p-3">Channel</th>
                <th className="p-3">Emailed</th><th className="p-3">Read</th><th className="p-3">Sent</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((n) => (
                <tr key={n.id} className="border-b border-hairline">
                  <td className="p-3">{n.student}</td>
                  <td className="p-3 text-ink-500">{n.student_email || '—'}</td>
                  <td className="p-3 max-w-md">
                    {n.opportunity_link
                      ? <a href={n.opportunity_link} target="_blank" rel="noreferrer" className="text-terra-600 hover:underline">{n.opportunity}</a>
                      : n.opportunity}
                  </td>
                  <td className="p-3">{n.channel}</td>
                  <td className="p-3">
                    <span className={`px-2 py-0.5 rounded text-xs ${
                      n.email_sent ? 'bg-sage-100 text-sage-600' : 'bg-rust-100 text-rust-500'}`}>
                      {n.email_sent ? 'Sent' : 'Not sent'}
                    </span>
                  </td>
                  <td className="p-3">{n.is_read ? '✓' : ''}</td>
                  <td className="p-3 text-ink-500">{n.sent_at ? n.sent_at.slice(0, 16).replace('T', ' ') : '—'}</td>
                </tr>
              ))}
              {!rows.length && <tr><td className="p-3 text-ink-400">No notifications{filter === '0' ? ' with a failed email' : ''}.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function SettingsTab() {
  const [form, setForm] = useState(null)
  const [to, setTo] = useState('')
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(() => {
    api.get('/admin/settings/').then(setForm).catch((e) => setError(e.message))
  }, [])
  useEffect(load, [load])

  const set = (field) => (e) => {
    const value = e.target.type === 'checkbox' ? e.target.checked : e.target.value
    setForm((f) => ({ ...f, [field]: value }))
  }

  const save = async () => {
    setSaving(true); setMessage(''); setError('')
    try {
      const saved = await api.put('/admin/settings/', form)
      setForm(saved)
      setMessage('Settings saved.')
    } catch (e) {
      setError(e.message)
    } finally {
      setSaving(false)
    }
  }

  const test = async () => {
    setSaving(true); setMessage(''); setError('')
    try {
      const res = await api.post('/admin/settings/test-email/', { to })
      setMessage(`Test email sent to ${res.to} via ${res.backend}.`)
    } catch (e) {
      setError(e.message)
    } finally {
      setSaving(false)
    }
  }

  if (!form) return <p className="text-ink-500">Loading settings…</p>
  return (
    <div className="max-w-lg space-y-4">
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={form.enabled} onChange={set('enabled')} />
        <span>Enable SMTP delivery (uses the console backend when off)</span>
      </label>
      {[
        ['host', 'Host', 'text'], ['port', 'Port', 'number'],
        ['username', 'Username', 'text'], ['password', 'Password', 'password'],
        ['from_email', 'From email', 'text'],
      ].map(([field, label, type]) => (
        <label key={field} className="block">
          <span className="text-xs text-ink-500">{label}</span>
          <input
            type={type}
            value={form[field]}
            onChange={set(field)}
            placeholder={field === 'password' && form.has_password ? '(unchanged)' : ''}
            className="w-full mt-1 bg-white border border-hairline rounded px-3 py-1.5 text-sm"
          />
        </label>
      ))}
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={form.use_tls} onChange={set('use_tls')} />
        <span>Use TLS</span>
      </label>
      <div className="flex gap-2">
        <button onClick={save} disabled={saving} className="px-3 py-1.5 rounded text-sm bg-terra-500 hover:bg-terra-600 text-paper disabled:opacity-50">
          Save settings
        </button>
      </div>
      <div className="flex gap-2 items-center">
        <input
          value={to}
          onChange={(e) => setTo(e.target.value)}
          placeholder="test@example.com"
          className="bg-white border border-hairline rounded px-3 py-1.5 text-sm flex-1"
        />
        <button onClick={test} disabled={saving || !to} className="px-3 py-1.5 rounded text-sm bg-paper-2 hover:bg-terra-100 text-ink border border-hairline disabled:opacity-50">
          Send test email
        </button>
      </div>
      {message && <p className="text-sage-600 text-sm">{message}</p>}
      {error && <p className="text-rust-500 text-sm">{error}</p>}
    </div>
  )
}

export default function Admin() {
  const [tab, setTab] = useState('Overview')
  const [exporting, setExporting] = useState(false)
  const [stats, setStats] = useState(null)

  useEffect(() => {
    api.get('/admin/stats/').then(setStats).catch(() => setStats(null))
  }, [])

  return (
    <div>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Admin Panel</h1>
          <p className="text-ink-500 text-sm mt-1">Bot health, data review, users and email settings.</p>
        </div>
        <button
          type="button"
          onClick={() => setExporting(true)}
          className="px-4 py-2 rounded text-sm font-semibold bg-terra-500 hover:bg-terra-600 text-paper"
        >
          Export Data
        </button>
      </header>
      {exporting && <AdminExportDialog onClose={() => setExporting(false)} />}
      <div className="flex gap-2 mb-6 flex-wrap">
        {TABS.map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-3 py-1.5 rounded text-sm ${tab === t ? 'bg-terra-500 text-paper' : 'bg-linen text-ink-700 hover:bg-paper-2 border border-hairline'}`}
          >
            {t}
          </button>
        ))}
      </div>
      {tab === 'Overview' && <Overview stats={stats} />}
      {tab === 'Bot Runs' && <BotRunsTab />}
      {tab === 'Applications' && <ApplicationsTab />}
      {tab === 'Opportunities' && <OpportunitiesTab />}
      {tab === 'Users' && <UsersTab />}
      {tab === 'Notifications' && <NotificationsTab />}
      {tab === 'Settings' && <SettingsTab />}
    </div>
  )
}
