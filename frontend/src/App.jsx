import { useCallback, useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { api } from './api/client'
import Navbar from './components/Navbar'
import { useAuth } from './context/AuthContext'
import Admin from './pages/Admin'
import ApplicationWorkspace from './pages/ApplicationWorkspace'
import Applications from './pages/Applications'
import Dashboard from './pages/Dashboard'
import Internships from './pages/Internships'
import Login from './pages/Login'
import Notifications from './pages/Notifications'
import Profile from './pages/Profile'
import Register from './pages/Register'
import { MockScholarshipForm, MockInternshipForm } from './components/MockApplications';

function Shell() {
  const { user, loading } = useAuth()
  const [unread, setUnread] = useState(0)

  const refreshUnread = useCallback(() => {
    if (!user) return
    api
      .get('/notifications/')
      .then((list) => setUnread(list.filter((n) => !n.is_read).length))
      .catch(() => setUnread(0))
  }, [user])

  useEffect(() => {
    refreshUnread()
  }, [refreshUnread])

  return (
    <div className="min-h-screen bg-paper text-ink">
      <Navbar unread={unread} />
      <main className="max-w-6xl mx-auto px-6 py-8">
        {loading ? (
          <p className="text-ink-500">Loading...</p>
        ) : (
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route
              path="/login"
              element={user ? <Navigate to="/" replace /> : <Login />}
            />
            <Route
              path="/register"
              element={user ? <Navigate to="/" replace /> : <Register />}
            />
            <Route
              path="/profile"
              element={user ? <Profile /> : <Navigate to="/login" replace />}
            />
            <Route
              path="/notifications"
              element={user ? <Notifications onChanged={refreshUnread} /> : <Navigate to="/login" replace />}
            />
            <Route
              path="/internships"
              element={user ? <Internships /> : <Navigate to="/login" replace />}
            />
            <Route
              path="/applications"
              element={user ? <Applications /> : <Navigate to="/login" replace />}
            />
            <Route
              path="/applications/new/:internshipId"
              element={user ? <ApplicationWorkspace /> : <Navigate to="/login" replace />}
            />
            <Route
              path="/admin"
              element={user?.is_staff ? <Admin /> : <Navigate to="/" replace />}
            />
            <Route path="*" element={<Navigate to="/" replace />} />
            <Route path="/external-app/scholarship" element={<MockScholarshipForm />} />
        <Route path="/external-app/internship" element={<MockInternshipForm />} />
          </Routes>
        )}
      </main>
    </div>
  )
}

export default function App() {
  return <Shell />
}
