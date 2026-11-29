import {
  Activity, ArrowUpRight, CircleHelp, LayoutDashboard, LifeBuoy, Ticket,
} from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { useReadiness } from './status'

const navigation = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/tickets', label: 'Tickets', icon: Ticket },
  { to: '/status', label: 'System status', icon: Activity },
]

function ServiceStatus() {
  const readiness = useReadiness()
  const status = readiness.isFetching ? 'Checking services'
    : readiness.isError ? 'Status check failed'
    : readiness.data === 'ready' ? 'Operational'
    : 'Temporarily unavailable'

  return (
    <section className="panel status-panel" aria-labelledby="service-heading">
      <div className="panel-icon"><Activity size={21} aria-hidden="true" /></div>
      <div className="min-w-0 grow">
        <h2 id="service-heading">Platform readiness</h2>
        <p>API connectivity, database schema and vector extension.</p>
        <div className="status-line" role="status">
          <span className="status-dot" data-ready={status === 'Operational'} />
          {status}
        </div>
      </div>
      <button type="button" onClick={() => void readiness.refetch()} disabled={readiness.isFetching}>
        Recheck
      </button>
    </section>
  )
}

function Overview() {
  return (
    <>
      <section className="intro">
        <span className="intro-label">IT support workspace</span>
        <h1>Workspace overview</h1>
        <p>Find the ticket workspace and check whether the platform is ready.</p>
      </section>
      <div className="grid gap-4">
        <ServiceStatus />
        <Link to="/tickets" className="panel shortcut">
          <div className="panel-icon"><Ticket size={21} aria-hidden="true" /></div>
          <div className="grow">
            <h2>Tickets</h2>
            <p>Employee support requests</p>
          </div>
          <ArrowUpRight size={20} aria-hidden="true" />
        </Link>
      </div>
    </>
  )
}

function Tickets() {
  return (
    <>
      <h1>Tickets</h1>
      <section className="panel empty-panel" aria-labelledby="tickets-heading">
        <div className="panel-icon"><Ticket size={24} aria-hidden="true" /></div>
        <h2 id="tickets-heading">Ticket intake is coming later</h2>
        <p>Requests and ticket history will appear here once intake is enabled.</p>
      </section>
    </>
  )
}

function Status() {
  return (
    <>
      <h1>System status</h1>
      <ServiceStatus />
    </>
  )
}

export function App() {
  const { pathname } = useLocation()
  const mainRef = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)
  const page = navigation.find(({ to }) => to === pathname)?.label ?? 'Page not found'

  useEffect(() => {
    document.title = `${page} | ResolveAI`
    if (previousPath.current !== pathname) {
      mainRef.current?.focus()
      previousPath.current = pathname
    }
  }, [page, pathname])

  return (
    <div className="shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="sidebar">
        <Link className="brand" to="/">
          <span className="brand-icon"><LifeBuoy size={22} aria-hidden="true" /></span>
          ResolveAI
        </Link>
        <nav aria-label="Workspace">
          {navigation.map(({ to, label, icon: Icon }) => (
            <NavLink end key={to} to={to}>
              <Icon size={19} aria-hidden="true" /> {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="workspace">
        <header className="topbar">Workspace <span aria-hidden="true">/</span> <strong>{page}</strong></header>
        <main className="content" id="main-content" ref={mainRef} tabIndex={-1}>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/tickets" element={<Tickets />} />
            <Route path="/status" element={<Status />} />
            <Route path="*" element={
              <>
                <h1>Page not found</h1>
                <section className="panel empty-panel">
                  <CircleHelp size={32} aria-hidden="true" />
                  <Link className="text-link" to="/">Return to overview</Link>
                </section>
              </>
            } />
          </Routes>
        </main>
      </div>
    </div>
  )
}
