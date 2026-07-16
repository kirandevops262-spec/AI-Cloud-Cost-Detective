import { Link, useLocation, useNavigate } from 'react-router-dom'
import { clearToken, isAuthenticated } from '../auth'

export default function Navbar() {
  const navigate = useNavigate()
  const location = useLocation()

  if (!isAuthenticated()) {
    return null
  }

  const linkClass = (path: string) =>
    `rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
      location.pathname === path
        ? 'bg-accent/20 text-accent'
        : 'text-slate-300 hover:bg-surface-raised hover:text-white'
    }`

  function handleLogout() {
    clearToken()
    navigate('/login')
  }

  return (
    <header className="border-b border-surface-border bg-surface-raised/80 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4">
        <Link to="/dashboard" className="text-lg font-semibold text-white">
          AI Cloud Cost Detective
        </Link>
        <nav className="flex items-center gap-2">
          <Link to="/dashboard" className={linkClass('/dashboard')}>
            Dashboard
          </Link>
          <Link to="/history" className={linkClass('/history')}>
            History
          </Link>
          <button
            type="button"
            onClick={handleLogout}
            className="rounded-lg px-3 py-2 text-sm font-medium text-slate-300 transition-colors hover:bg-red-500/10 hover:text-red-300"
          >
            Logout
          </button>
        </nav>
      </div>
    </header>
  )
}
