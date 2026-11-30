import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import type { Session } from './session'

type Ticket = {
  active_wait?: { id: string; kind: 'clarification'; question: string; deadline: string } | null
  id: string; reference: string; summary: string; description: string; status: string
  row_version: number; updated_at: string; reported_impact: string; public_outcome: string | null
  allowed_actions: string[]; effective_priority?: string; category?: string; queue_id?: string
  verified_impact?: string; verified_urgency?: string; assignee_id?: string
}
type Message = { advanced_wait?: boolean; id: string; author_display_name: string; audience: string; body: string; created_at: string }
type Page<T> = { items: T[]; next_cursor: string | null }
const impacts = ['individual', 'team', 'broad']
const urgencies = ['immediate', 'time_sensitive', 'routine']
const categories = {
  vpn_connectivity: 'VPN / connectivity', identity_access: 'Identity / access',
  email_collaboration: 'Email / collaboration', software_apps: 'Software / apps', other_unknown: 'Other / unknown',
}
const statuses = ['submitted', 'in_progress', 'awaiting_employee', 'awaiting_approval', 'resolved', 'closed', 'cancelled']
const priorities = [['p3', 'p4', 'p4'], ['p2', 'p3', 'p4'], ['p1', 'p2', 'p3']]
const label = (value: string) => value.charAt(0).toUpperCase() + value.slice(1).replaceAll('_', ' ')
const date = (value: string) => new Date(value).toLocaleString()

class TicketError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

async function request<T>(path: string, signal?: AbortSignal, command?: { body: object; csrf: string; key: string }): Promise<T> {
  const response = await fetch('/api/v1/tickets' + path, {
    signal,
    ...(command && { method: 'POST', body: JSON.stringify(command.body), headers: {
      'Content-Type': 'application/json', 'X-CSRF-Token': command.csrf, 'Idempotency-Key': command.key,
    } }),
  })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new TicketError(response.status, error.message ?? 'Request failed. Try again.')
  }
  return response.json()
}

function useCommand<T>(session: Session, path: string, success?: (data: T) => void) {
  const client = useQueryClient()
  const receipt = useRef({ payload: '', key: '' })
  return useMutation({
    mutationFn: (body: object) => {
      const payload = JSON.stringify(body)
      if (receipt.current.payload !== payload) receipt.current = { payload, key: crypto.randomUUID() }
      return request<T>(path, undefined, { body, csrf: session.csrf_token, key: receipt.current.key })
    },
    onSuccess: (data) => {
      receipt.current = { payload: '', key: '' }
      success?.(data)
      void client.invalidateQueries({ queryKey: ['tickets'] })
    },
    onError: (error) => {
      if (error instanceof TicketError && [401, 403, 404, 409].includes(error.status)) {
        void client.invalidateQueries({ queryKey: ['tickets'] })
        void client.invalidateQueries({ queryKey: ['session'] })
      }
    },
  })
}

function Failure({ error, retry }: { error: Error; retry?: () => void }) {
  return <div className="ticket-error" role="alert">{error.message}
    {retry && <button type="button" onClick={retry}>Try again</button>}</div>
}

function Options({ values }: { values: string[] }) {
  return <>{values.map(value => <option key={value} value={value}>{label(value)}</option>)}</>
}

function Pagination({ previous, next, change }: { previous: boolean; next?: string | null; change: (cursor: string | null) => void }) {
  if (!previous && !next) return null
  return <nav className="ticket-pagination" aria-label="List pages">
    {previous && <button onClick={() => change(null)}>First page</button>}
    {next && <button onClick={() => change(next)}>Next page</button>}
  </nav>
}

export function TicketList({ session, staff }: { session: Session; staff?: boolean }) {
  const [search, setSearch] = useSearchParams()
  const query = useQuery({
    queryKey: ['tickets', session.actor.id, 'list', search.toString()],
    queryFn: ({ signal }) => request<Page<Ticket>>('?' + search.toString(), signal),
    retry: false,
  })
  const queues = session.grants.filter(g => g.capability === 'queue.read')
  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setSearch(new URLSearchParams([...data].filter(([, value]) => value).map(([key, value]) => [key, String(value)])))
  }
  return <>
    <section className="intro ticket-heading"><div><h1>{staff ? 'Support queues' : 'My tickets'}</h1>
      <p>{staff ? 'Review and work tickets in your assigned queues.' : 'Track your requests and replies from IT support.'}</p></div>
      {!staff && <Link className="primary ticket-link" to="/tickets/new">New ticket</Link>}
    </section>
    <form className="panel ticket-filters" onSubmit={filter} key={search.toString()}>
      <label>Status<select name="status" defaultValue={search.get('status') ?? ''}>
        <option value="">All statuses</option><Options values={statuses} />
      </select></label>
      {staff && <>
        <label>Queue<select name="queue" defaultValue={search.get('queue') ?? ''}><option value="">All accessible queues</option>
          {queues.map(g => <option key={g.queue_id} value={g.queue_id ?? ''}>{g.queue_name}</option>)}</select></label>
        <label>Category<select name="category" defaultValue={search.get('category') ?? ''}><option value="">All categories</option>
          {Object.entries(categories).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
        <label>Priority<select name="priority" defaultValue={search.get('priority') ?? ''}><option value="">All priorities</option>
          {['p1', 'p2', 'p3', 'p4'].map(value => <option key={value} value={value}>{value.toUpperCase()}</option>)}</select></label>
        <label>Assignment<select name="assignment" defaultValue={search.get('assignment') ?? ''}><option value="">Any assignment</option>
          <option value="mine">Assigned to me</option><option value="unassigned">Unassigned</option></select></label>
      </>}
      <button type="submit">Apply filters</button>
    </form>
    {query.isPending && <p role="status">Loading tickets…</p>}
    {query.isError && <Failure error={query.error} retry={() => void query.refetch()} />}
    {query.isSuccess && (query.data.items.length ? <ul className="panel ticket-list">
      {query.data.items.map(ticket => <li key={ticket.id}>
        <Link to={`/${staff ? 'queues' : 'tickets'}/${ticket.id}`}>
          <small>{ticket.reference}</small><strong>{ticket.summary}</strong>
          <small>Updated {date(ticket.updated_at)}</small>
        </Link>
        <span className="ticket-badge">{label(ticket.status)}</span>
        {staff && <span>{ticket.effective_priority?.toUpperCase() ?? 'Untriaged'}</span>}
      </li>)}
    </ul> : <section className="panel empty-panel"><h2>No tickets to show</h2><p>{staff ? 'New tickets in your scope will appear here.' : 'Submit a support request or change your filters.'}</p></section>)}
    <Pagination previous={search.has('cursor')} next={query.data?.next_cursor} change={cursor => {
      const next = new URLSearchParams(search)
      if (cursor) next.set('cursor', cursor)
      else next.delete('cursor')
      setSearch(next)
    }} />
  </>
}

export function TicketCreate({ session }: { session: Session }) {
  const navigate = useNavigate()
  const save = useCommand<Ticket>(session, '', ticket => navigate('/tickets/' + ticket.id))
  return <>
    <Link className="text-link" to="/tickets">My tickets</Link>
    <section className="intro"><h1>New ticket</h1><p>Describe the issue and who it affects.</p></section>
    <form className="panel ticket-form" aria-busy={save.isPending} onSubmit={event => {
      event.preventDefault()
      const fields = Object.fromEntries(new FormData(event.currentTarget))
      save.mutate(Object.fromEntries(Object.entries(fields).filter(([, value]) => value)))
    }}>
      <label>Summary<input name="summary" required maxLength={200} /></label>
      <label>Description<textarea name="description" required maxLength={8000} rows={5} /></label>
      <label>Reported impact<select name="reported_impact" required defaultValue="">
        <option disabled value="">Select impact</option><Options values={impacts} /></select></label>
      <label>Device hint (optional)<input name="device_hint" maxLength={200} /></label>
      <label>Service hint (optional)<input name="service_hint" maxLength={200} /></label>
      {save.error && <Failure error={save.error} />}
      <button className="primary" disabled={save.isPending}>{save.isPending ? 'Submitting…' : 'Submit ticket'}</button>
    </form>
  </>
}

function TicketAction({ children, title, path, session, ticket, payload, confirm }: {
  children?: ReactNode; title: string; path: string; session: Session; ticket: Ticket
  payload: (data: FormData) => object; confirm?: boolean
}) {
  const save = useCommand<Ticket>(session, '/' + ticket.id + path)
  return <details className="panel ticket-action"><summary>{title}</summary>
    <form className="ticket-form" onSubmit={event => {
      event.preventDefault()
      if (confirm && !window.confirm(title + ' ' + ticket.reference + '?')) return
      const data = new FormData(event.currentTarget)
      save.mutate({ ...payload(data), expected_version: ticket.row_version, reason: data.get('reason') })
    }}>
      {children}
      <label>Reason<input name="reason" required maxLength={200} /></label>
      {save.error && <Failure error={save.error} />}
      {save.isSuccess && <p role="status">Ticket updated.</p>}
      <button disabled={save.isPending} className="primary">{save.isPending ? 'Saving…' : title}</button>
    </form>
  </details>
}

function Conversation({ session, ticket, staff }: { session: Session; ticket: Ticket; staff?: boolean }) {
  const [cursor, setCursor] = useState<string | null>(null)
  const form = useRef<HTMLFormElement>(null)
  const path = '/' + ticket.id + '/messages'
  const messages = useQuery({
    queryKey: ['tickets', session.actor.id, ticket.id, 'messages', cursor],
    queryFn: ({ signal }) => request<Page<Message>>(path + (cursor ? '?' + new URLSearchParams({ cursor }) : ''), signal),
    retry: false,
  })
  const send = useCommand<Message>(session, path, () => { form.current?.reset(); setCursor(null) })
  return <section className="panel ticket-conversation" aria-labelledby="conversation">
    <h2 id="conversation">Conversation</h2>
    {messages.isPending && <p role="status">Loading messages…</p>}
    {messages.isError && <Failure error={messages.error} retry={() => void messages.refetch()} />}
    {messages.isSuccess && (messages.data.items.length ? <ol className="ticket-messages">
      {messages.data.items.map(message => <li key={message.id}>
        <strong>{message.author_display_name}</strong> <small>{date(message.created_at)}</small>
        {message.audience === 'internal' && <span className="ticket-badge">Internal note</span>}
        <p>{message.body}</p>
      </li>)}
    </ol> : <p>No replies yet.</p>)}
    <Pagination previous={!!cursor} next={messages.data?.next_cursor} change={setCursor} />
    {(!messages.isError || !(messages.error instanceof TicketError) || messages.error.status >= 500) &&
      <form ref={form} className="ticket-form" onSubmit={event => {
        event.preventDefault()
        const data = new FormData(event.currentTarget)
        const submitter = (event.nativeEvent as SubmitEvent).submitter
        const reply = submitter?.getAttribute('value') === 'clarification'
        send.mutate({ body: data.get('body'), audience: data.get('audience') ?? 'public',
          ...(reply && ticket.active_wait ? { wait_id: ticket.active_wait.id } : {}) })
      }}>
        {staff && <label>Audience<select name="audience"><option value="public">Public reply</option>
          <option value="internal">Internal note</option></select></label>}
        {ticket.active_wait && <div>
          <p>{ticket.active_wait.question}</p>
          <p>Reply by {date(ticket.active_wait.deadline)}.</p>
        </div>}
        <label>Message<textarea name="body" rows={3} required maxLength={8000} /></label>
        {send.error && <Failure error={send.error} />}
        {send.isSuccess && <p role="status">{send.data?.advanced_wait ? 'Clarification sent.' : 'Message posted.'}</p>}
        <button className="primary" disabled={send.isPending}>{send.isPending ? 'Posting…' : 'Post message'}</button>
        {ticket.active_wait && <button value="clarification" disabled={send.isPending}>Send clarification</button>}
      </form>}
  </section>
}

export function TicketDetail({ session, staff }: { session: Session; staff?: boolean }) {
  const { id } = useParams()
  const query = useQuery({
    queryKey: ['tickets', session.actor.id, id],
    queryFn: ({ signal }) => request<Ticket>('/' + id, signal), retry: false,
    refetchInterval: query => !staff && query.state.data &&
      ['submitted', 'awaiting_employee'].includes(query.state.data.status) ? 3000 : false,
  })
  const back = <Link className="text-link" to={staff ? '/queues' : '/tickets'}>{staff ? 'Support queues' : 'My tickets'}</Link>
  if (query.isPending) return <>{back}<p role="status">Loading ticket…</p></>
  if (query.isError) return <>{back}<h1>Ticket unavailable</h1><Failure error={query.error} retry={() => void query.refetch()} /></>
  const ticket = query.data
  const grants = session.grants.filter(g => g.capability === 'queue.assign' &&
    session.grants.some(read => read.capability === 'queue.read' && read.queue_id === g.queue_id))
  const action = (name: string) => ticket.allowed_actions.includes(name)
  return <>{back}
    <section className="intro"><p>{ticket.reference}</p><h1>{ticket.summary}</h1>
      <span className="ticket-badge">{label(ticket.status)}</span>
      {staff && <span className="ticket-badge">{ticket.effective_priority?.toUpperCase() ?? 'Untriaged'}</span>}
    </section>
    <div className="ticket-detail">
      <div className="ticket-column">
        <section className="panel ticket-conversation"><h2>Request details</h2>
          <p className="ticket-body">{ticket.description}</p>
          <p>Reported impact <strong>{label(ticket.reported_impact)}</strong></p>
          {staff && ticket.queue_id && <p>Queue <strong>{grants.find(g => g.queue_id === ticket.queue_id)?.queue_name ??
            session.grants.find(g => g.queue_id === ticket.queue_id)?.queue_name}</strong></p>}
          {ticket.category && <p>Category <strong>{categories[ticket.category as keyof typeof categories]}</strong></p>}
          {ticket.public_outcome && <><h3>Resolution</h3><p className="ticket-body">{ticket.public_outcome}</p></>}
        </section>
        <Conversation key={ticket.id} ticket={ticket} session={session} staff={staff} />
      </div>
      <div className="ticket-column">
        {action('assign') && <TicketAction title="Assign ticket" path="/assign" ticket={ticket} session={session}
          payload={data => ({ queue_id: data.get('queue'), assignee_id: data.get('assign_self') ? session.actor.id : null })}>
          <label>Destination queue<select name="queue" required defaultValue={ticket.queue_id ?? ''}>
            <option value="" disabled>Select queue</option>{grants.map(g => <option key={g.queue_id} value={g.queue_id ?? ''}>{g.queue_name}</option>)}</select></label>
          <label className="ticket-check"><input type="checkbox" name="assign_self" defaultChecked={ticket.assignee_id === session.actor.id} /> Assign to me</label>
        </TicketAction>}
        {action('triage_override') && <TicketAction title="Update triage" path="/triage-override" ticket={ticket} session={session}
          payload={data => ({
            category: data.get('category'), verified_impact: data.get('impact'), verified_urgency: data.get('urgency'),
            effective_priority: priorities[impacts.indexOf(String(data.get('impact')))][urgencies.indexOf(String(data.get('urgency')))],
          })}>
          <label>Category<select name="category" defaultValue={ticket.category}>{Object.entries(categories).map(([value, name]) =>
            <option key={value} value={value}>{name}</option>)}</select></label>
          <label>Verified impact<select name="impact" defaultValue={ticket.verified_impact}><Options values={impacts} /></select></label>
          <label>Verified urgency<select name="urgency" defaultValue={ticket.verified_urgency}><Options values={urgencies} /></select></label>
        </TicketAction>}
        {['resolve', 'close', 'cancel', 'reopen'].filter(action).map(name => <TicketAction key={name}
          title={label(name) + ' ticket'} path="/transitions" ticket={ticket} session={session} confirm
          payload={data => ({ action: name, ...(name === 'resolve' ? { outcome: data.get('outcome') } : {}) })}>
          {name === 'resolve' && <label>Public resolution<textarea name="outcome" required maxLength={8000} /></label>}
        </TicketAction>)}
      </div>
    </div>
  </>
}
