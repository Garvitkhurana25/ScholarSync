import { Link, NavLink } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function Navbar({ unread }) {
  const { user, logout } = useAuth()

  const linkClass = ({ isActive }) =>
    isActive ? 'text-terra-400 font-medium' : 'text-ink-700 hover:text-terra-400'

  return (
    <nav className="sticky top-0 z-10 border-b border-hairline bg-paper/85 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-3">
        <Link to="/" className="group flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg border border-terra-400/40 bg-terra-100 font-serif text-lg font-bold text-terra-400 shadow-[0_0_14px_-3px_rgba(217,166,76,0.55)] transition group-hover:shadow-[0_0_18px_-2px_rgba(217,166,76,0.8)]">
            S
          </span>
          <span className="font-serif text-xl font-bold tracking-tight text-ink">
            ScholarSync
          </span>
        </Link>
        <div className="flex items-center gap-5 text-sm">
          <NavLink to="/" className={linkClass}>
            Opportunities
          </NavLink>
          {user ? (
            <>
              <NavLink to="/internships" className={linkClass}>
                Internships
              </NavLink>
              <NavLink to="/applications" className={linkClass}>
                Applications
              </NavLink>
              <NavLink to="/notifications" className={`relative ${linkClass({ isActive: false })}`}>
                Alerts
                {unread > 0 && (
                  <span className="absolute -top-2 -right-4 rounded-full bg-terra-500 px-1.5 py-0.5 text-xs font-semibold text-paper">
                    {unread}
                  </span>
                )}
              </NavLink>
              <NavLink to="/profile" className={linkClass}>
                Profile
              </NavLink>
              {user.is_staff && (
                <NavLink to="/admin" className={linkClass}>
                  Admin
                </NavLink>
              )}
              <button onClick={logout} className="text-ink-500 transition hover:text-terra-400">
                Logout
              </button>
            </>
          ) : (
            <>
              <NavLink to="/login" className={linkClass}>
                Login
              </NavLink>
              <NavLink
                to="/register"
                className="rounded-md bg-linear-to-r from-terra-600 to-terra-500 px-3 py-1.5 font-semibold text-paper transition hover:from-terra-500 hover:to-terra-400"
              >
                Register
              </NavLink>
            </>
          )}
        </div>
      </div>
    </nav>
  )
}
