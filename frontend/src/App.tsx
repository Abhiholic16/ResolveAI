import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, ArrowRight, ClipboardCheck, LayoutDashboard, LifeBuoy, Ticket, Layers, LogOut, ShieldCheck } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { SessionError, sessionRequest, type Session } from './session'
import { useReadiness } from './status'
import { Knowledge } from './Knowledge'
import { TicketCreate, TicketDetail, TicketList } from './Tickets'

const sessionKey = ['session']
const navigation = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/tickets', label: 'My tickets', icon: Ticket },
  { to: '/queues', label: 'Support queues', icon: Layers },
  { to: '/approvals', label: 'Approval review', icon: ClipboardCheck },
  { to: '/knowledge', label: 'Knowledge', icon: ClipboardCheck },
  { to: '/operations', label: 'Operations', icon: ShieldCheck },
  { to: '/status', label: 'System status', icon: Activity },
]
const roles = { employee: 'Employee', engineer: 'Support engineer', admin: 'Administrator' }

function canOpen(path: string, session: Session) {
  const has = (capability: string) => session.grants.some(grant => grant.capability === capability)
  switch (path) {
    case '/tickets': return session.actor.role === 'employee'
    case '/queues': return session.actor.role === 'engineer' && (has('queue.read') || has('ticket.backlog'))
    case '/approvals': return has('approval.review')
    case '/knowledge': return session.actor.role !== 'employee' && has('knowledge.review')
    case '/operations': return has('operations.read')
    default: return true
  }
}

function Brand() {
  return <Link className="brand" to="/">
    <span className="brand-icon"><LifeBuoy size={22} aria-hidden="true" /></span>ResolveAI
  </Link>
}

function ServiceStatus() {
  const readiness = useReadiness()
  const status = readiness.isFetching ? 'Checking services'
    : readiness.isError ? 'Status check failed'
    : readiness.data === 'ready' ? 'Operational' : 'Temporarily unavailable'
  return (
    <section className="panel status-panel" aria-labelledby="service-heading">
      <div className="panel-icon"><Activity size={21} aria-hidden="true" /></div>
      <div className="min-w-0 grow">
        <h2 id="service-heading">Platform readiness</h2>
        <p>API connectivity, database schema and vector extension.</p>
        <div className="status-line" role="status">
          <span className="status-dot" data-ready={status === 'Operational'} />{status}
        </div>
      </div>
      <button type="button" onClick={() => void readiness.refetch()} disabled={readiness.isFetching}>Recheck</button>
    </section>
  )
}

function Login({ onLogin }: { onLogin: (session: Session) => void }) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const data = new FormData(event.currentTarget)
    const login = String(data.get('login')).trim()
    if (!login) {
      setError('Enter your login identifier.')
      return
    }
    setPending(true)
    setError('')
    try {
      const session = await sessionRequest('POST', 'login', { login, password: String(data.get('password')) })
      if (session) onLogin(session)
    } catch (failure) {
      setError(failure instanceof SessionError
        ? failure.message : 'Could not reach ResolveAI. Try again.')
    } finally {
      setPending(false)
    }
  }
  return (
    <div className="login-shell">
      <aside className="login-brand">
        <Brand />
        <div><LifeBuoy size={54} strokeWidth={1.25} aria-hidden="true" />
          <p>IT support workspace</p>
        </div>
      </aside>
      <main className="login-main" id="main-content" tabIndex={-1}>
        <form className="login-form" onSubmit={submit} aria-busy={pending}>
          <h1>Sign in to ResolveAI</h1>
          <p>Use your assigned workspace account.</p>
          <label htmlFor="login">Login</label>
          <input id="login" name="login" autoComplete="username" maxLength={254} required />
          <label htmlFor="password">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password" maxLength={256} required />
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="primary" type="submit" disabled={pending}>
            {pending ? 'Signing in…' : 'Sign in'} <ArrowRight size={18} aria-hidden="true" />
          </button>
          <Link className="text-link" to="/status">System status</Link>
        </form>
      </main>
    </div>
  )
}

function ScopePage({ session, kind }: { session: Session; kind: 'queues' | 'approvals' }) {
  const queues = kind === 'queues'
  const grants = session.grants.filter(g => g.capability === (queues ? 'queue.read' : 'approval.review'))
  return <>
    <section className="intro">
      <h1>{queues ? 'Support queues' : 'Approval review'}</h1>
      <p>{queues ? 'Queues assigned to your account.' : 'Queues covered by your review grant.'}</p>
    </section>
    <ul className="scope-grid">
      {grants.map(g => <li key={g.queue_id} className="panel scope-card">
        <div className="panel-icon">{queues ? <Layers size={20} /> : <ClipboardCheck size={20} />}</div>
        <h2>{g.queue_name}</h2>
      </li>)}
    </ul>
    <p className="availability">{queues ? 'Case lists will be available when ticket management is enabled.' : 'You can see your approval scope here. Approval decisions are not enabled.'}</p>
  </>
}

function Overview({ session }: { session: Session }) {
  const links = navigation.slice(1).filter(({ to }) => canOpen(to, session))
  return <>
    <section className="intro">
      <span className="intro-label">{roles[session.actor.role]} workspace</span>
      <h1>Workspace overview</h1>
      <p>Welcome, {session.actor.display_name}. Open a workspace area below.</p>
    </section>
    {session.actor.role === 'employee' && <Link className="primary ticket-link workspace-cta" to="/tickets/new">Create ticket</Link>}
    <div className="scope-grid">
      {links.map(({ to, label, icon: Icon }) => <Link key={to} to={to} className="panel shortcut">
        <div className="panel-icon"><Icon size={21} aria-hidden="true" /></div>
        <h2 className="grow">{label}</h2><ArrowRight size={18} aria-hidden="true" />
      </Link>)}
    </div>
  </>
}

export function App() {
  const location = useLocation()
  const navigate = useNavigate()
  const client = useQueryClient()
  const query = useQuery({
    queryKey: sessionKey, queryFn: ({ signal }) => sessionRequest('GET', undefined, undefined, signal),
    refetchInterval: 30_000, refetchOnWindowFocus: true,
  })
  const session = query.isError ? null : query.data
  const signature = session ? JSON.stringify(session) : ''
  const previousIdentity = useRef(signature)
  const mainRef = useRef<HTMLElement>(null)
  const [signingOut, setSigningOut] = useState(false)
  const [logoutError, setLogoutError] = useState('')
  const path = location.pathname.toLowerCase().replace(/\/+$/, "") || "/"
  const page = path === '/login' ? 'Sign in'
    : navigation.find(({ to }) => to === path.split('/').slice(0, 2).join('/'))?.label ?? 'Page not found'

  function clearWorkspaceCache() {
    const filters = { predicate: (item: { queryKey: readonly unknown[] }) => item.queryKey[0] !== 'session' }
    void client.cancelQueries(filters)
    client.removeQueries(filters)
    client.getMutationCache().clear()
  }

  useLayoutEffect(() => {
    if (previousIdentity.current !== signature) {
      previousIdentity.current = signature
      clearWorkspaceCache()
    }
  }, [signature])

  useEffect(() => {
    document.title = `${page} | ResolveAI`
    mainRef.current?.focus()
  }, [path, session?.actor.id])

  function updateSession(next: Session | null) {
    void client.cancelQueries({ queryKey: sessionKey })
    clearWorkspaceCache()
    client.setQueryData(sessionKey, next)
  }

  async function logout() {
    if (!session || signingOut) return
    setSigningOut(true)
    setLogoutError('')
    try {
      await sessionRequest('DELETE', session.csrf_token)
      updateSession(null)
      navigate('/login', { replace: true })
    } catch {
      await query.refetch()
      setLogoutError('Could not sign out. Try again.')
    } finally {
      setSigningOut(false)
    }
  }

  const statusPage = path === '/status'
  if (!statusPage && query.isError) {
    return <main className="content"><h1>Workspace unavailable</h1>
      <p role="alert">Could not verify your session.</p>
      <button onClick={() => void query.refetch()} disabled={query.isFetching}>Try again</button>
      <Link className="text-link" to="/status"> System status</Link>
    </main>
  }
  if (!statusPage && query.isPending) return <main className="content" role="status">Checking your session…</main>
  if (!session && !statusPage) {
    if (path !== '/login') return <Navigate to="/login" replace state={{ from: path }} />
    return <Login onLogin={next => updateSession(next)} />
  }
  if (session && path === '/login') {
    const from = location.state?.from
    return <Navigate replace to={typeof from === 'string' && /^\/(tickets|queues)(\/[a-z0-9-]+)?$/.test(from) || navigation.some(item => item.to === from) ? from : '/'} />
  }

  function guarded(route: string, view: ReactNode) {
    return session && canOpen(route, session) ? view : <>
      <h1>Access denied</h1><p>Your account lacks access to this workspace area.</p>
      <Link className="text-link" to="/">Return to overview</Link>
    </>
  }

  const visible = navigation.filter(({ to }) => session ? canOpen(to, session) : to === '/status')
  return (
    <div className="shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="sidebar">
        <Brand />
        <nav aria-label="Workspace">
          {visible.map(({ to, label, icon: Icon }) => <NavLink end key={to} to={to}>
            <Icon size={19} aria-hidden="true" /> {label}
          </NavLink>)}
        </nav>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <strong>{page}</strong>
          {session ? <div className="account">
            <span>{session.actor.display_name}<small>{roles[session.actor.role]}</small></span>
            <button type="button" onClick={() => void logout()} disabled={signingOut}>
              <LogOut size={16} aria-hidden="true" /> {signingOut ? 'Signing out…' : 'Sign out'}
            </button>
          </div> : <Link className="text-link" to="/login">Sign in</Link>}
        </header>
        <main className="content" id="main-content" ref={mainRef} tabIndex={-1}>
          {logoutError && <p role="alert" className="form-error">{logoutError}</p>}
          <Routes>
            {session && <>
              <Route path="/" element={<Overview session={session} />} />
              <Route path="/tickets" element={guarded("/tickets", <TicketList key={signature} session={session} />)} />
              <Route path="/tickets/new" element={guarded("/tickets", <TicketCreate key={signature} session={session} />)} />
              <Route path="/tickets/:id" element={guarded("/tickets", <TicketDetail key={signature + path} session={session} />)} />
              <Route path="/queues" element={guarded("/queues", <TicketList key={signature} session={session} staff />)} />
              <Route path="/queues/:id" element={guarded("/queues", <TicketDetail key={signature + path} session={session} staff />)} />
              <Route path="/approvals" element={guarded("/approvals", <ScopePage session={session} kind="approvals" />)} />
              <Route path="/knowledge" element={guarded("/knowledge", <Knowledge key={signature} session={session} />)} />
              <Route path="/operations" element={guarded("/operations", <><h1>Operations</h1><ServiceStatus />
                <p className="availability">Audit views and job diagnostics will be available in a later phase.</p></>)} />
            </>}
            <Route path="/status" element={<><h1>System status</h1><ServiceStatus /></>} />
            <Route path="*" element={<><h1>Page not found</h1>
              <Link className="text-link" to="/">Return to overview</Link></>} />
          </Routes>
        </main>
      </div>
    </div>
  )
}
