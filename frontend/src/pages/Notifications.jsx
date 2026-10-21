import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'

export default function Notifications({ onChanged }) {
  const [notifications, setNotifications] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    api
      .get('/notifications/')
      .then((data) => {
        setNotifications(data)
        setLoading(false)
      })
      .catch((err) => {
        setError(err.message)
        setLoading(false)
      })
  }, [])

  const markRead = async (id) => {
    try {
      await api.post(`/notifications/${id}/read/`, {})
      const next = notifications.map((n) => (n.id === id ? { ...n, is_read: true } : n))
      setNotifications(next)
      onChanged?.()
    } catch {
      // ignore
    }
  }

  const markAllRead = async () => {
    try {
      await api.post('/notifications/read-all/', {})
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })))
      onChanged?.()
    } catch {
      // ignore
    }
  }

  const unread = notifications.filter((n) => !n.is_read).length

  return (
    <div>
      <header className="mb-6 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-ink">Alerts</h1>
          <p className="text-ink-500 text-sm mt-1">
            {unread > 0 ? `${unread} unread match alert(s)` : 'No unread alerts'}
          </p>
        </div>
        {unread > 0 && (
          <button
            onClick={markAllRead}
            className="shrink-0 text-xs bg-terra-500 hover:bg-terra-600 text-paper rounded px-3 py-1.5"
          >
            Mark all as read
          </button>
        )}
      </header>

      {loading ? (
        <p className="text-ink-500">Loading notifications...</p>
      ) : error ? (
        <p className="text-rust-500">Failed to load notifications: {error}</p>
      ) : notifications.length === 0 ? (
        <div className="bg-linen p-6 rounded-lg border border-hairline text-center">
          <p className="text-ink-700 font-medium">No alerts yet.</p>
          <p className="text-ink-500 text-sm mt-2">
            Add skills &amp; preferences — or upload your resume (pdf/docx) — on the
            <Link to="/profile" className="text-terra-600 hover:underline"> Profile page</Link>. New
            matching opportunities will appear here and in your inbox.
          </p>
        </div>
      ) : (
        <ul className="space-y-3">
          {notifications.map((n) => (
            <li
              key={n.id}
              className={`p-4 rounded-lg border ${
                n.is_read ? 'bg-linen/70 border-hairline' : 'bg-terra-50 border-terra-400'
              }`}
            >
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xs font-semibold text-terra-600 bg-terra-100 rounded-full px-2 py-0.5">
                      {n.opportunity?.opportunity_type}
                    </span>
                    {n.email_sent && (
                      <span className="text-xs text-ink-400">emailed</span>
                    )}
                  </div>
                  <h2 className="font-semibold text-ink">{n.opportunity?.title}</h2>
                  <p className="text-ink-500 text-sm line-clamp-2 mt-1">
                    {n.opportunity?.description}
                  </p>
                  <a
                    href={n.opportunity?.application_link}
                    className="inline-block text-terra-600 text-sm mt-2 hover:underline"
                  >
                    Apply →
                  </a>
                </div>
                {!n.is_read && (
                  <button
                    onClick={() => markRead(n.id)}
                    className="shrink-0 text-xs text-ink-500 hover:text-terra-600 border border-hairline rounded px-2 py-1"
                  >
                    Mark read
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
