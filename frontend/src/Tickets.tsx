import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import type { Session } from './session'
import { EngineerOutcome, RelatedHistory } from './Knowledge'

type Ticket = {
  active_wait?: { id: string; kind: 'clarification' | 'confirmation'; question: string; deadline: string } | null
  has_investigation?: boolean
  engineer_outcome?: string
  engineer_suggestion_wait?: { id: string; deadline: string } | null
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
const ticketStatus = (value: string) => ({ submitted: 'New', in_progress: 'In progress',
  awaiting_employee: 'Needs your reply', awaiting_approval: 'Awaiting approval',
  resolved: 'Resolved', closed: 'Closed', cancelled: 'Cancelled',
} as Record<string, string>)[value] ?? label(value)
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
      <p>{staff ? 'Review requests and assign work within your queues.' : 'Find your requests, next steps, and replies from IT support.'}</p></div>
      {!staff && <Link className="primary ticket-link" to="/tickets/new">Create ticket</Link>}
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
        <span className="ticket-badge">{staff && ticket.status === 'awaiting_employee' ? 'Waiting for employee' : ticketStatus(ticket.status)}</span>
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
    refetchInterval: !cursor && !['closed', 'cancelled'].includes(ticket.status) ? 4000 : false,
  })
  const client = useQueryClient()
  const clarification = !staff && ticket.active_wait?.kind === 'clarification' ? ticket.active_wait : null
  const messagesKey = ['tickets', session.actor.id, ticket.id, 'messages', null]
  const send = useCommand<Message>(session, path, message => {
    form.current?.reset()
    setCursor(null)
    client.setQueryData<Page<Message>>(messagesKey, previous => previous && ({
      ...previous, items: [message, ...previous.items.filter(item => item.id !== message.id)],
    }))
  })
  const submittedWait = useRef<string | null>(null)
  const busy = send.isPending || (!!clarification && send.isSuccess && clarification.id === submittedWait.current)
  function submitReply(body: FormDataEntryValue | null, audience: FormDataEntryValue = 'public') {
    if (busy) return
    submittedWait.current = clarification?.id ?? null
    send.mutate({ body, audience, ...(clarification ? { wait_id: clarification.id } : {}) })
  }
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
        submitReply(data.get('body'), data.get('audience') ?? 'public')
      }}>
        {staff && <label>Audience<select name="audience"><option value="public">Public reply</option>
          <option value="internal">Internal note</option></select></label>}
        {clarification && <div className="conversation-question">
          <strong>IT support needs your reply</strong>
          <p>{clarification.question}</p>
          <small>Reply by {date(clarification.deadline)}.</small>
        </div>}
        <label>Message<textarea name="body" rows={3} required maxLength={8000} /></label>
        {send.error && <Failure error={send.error} />}
        {send.isSuccess && <p role="status">{send.data?.advanced_wait ? 'Reply received. Your ticket will update here.' :
          submittedWait.current ? 'Message saved. That question is no longer open.' : 'Message posted.'}</p>}
        <div className="conversation-actions">
          <button className="primary" disabled={busy}>{send.isPending ? 'Sending…' : clarification ? 'Send clarification' : 'Post message'}</button>
          {clarification && <button type="button" disabled={busy} onClick={() => submitReply('Please escalate this ticket.')}>Ask for a human</button>}
        </div>
      </form>}
  </section>
}

type Citation = { source_id: string; version: number; chunk_id: string; title: string; body: string }
type CitationLink = Omit<Citation, 'body'>
type HistoricalMatch = {
  id: string; source_id: string; version: number; title: string; body: string
  payload: { root_cause: string; resolution: string; observed_outcome: string }
}
type InvestigationData = {
  state: string; handoff_message?: string; guidance?: (Citation & { supporting_citations?: CitationLink[] }) | null
  reason?: string; matches?: HistoricalMatch[]
  classification?: { category: string; reason: string; confidence: string; step?: number; references?: string[] }[]
  decision_calls?: number; diagnostic_reads?: number
  handoff?: {
    confidence: { estimate: number | null; kind: 'uncalibrated_estimate' }
    verified_citations: CitationLink[]
    actions: { step_key: string; outcome: string }[]
    observed_results: { kind: string; round_number?: number; outcome: string | null; confirmed: boolean | null }[]
    rationale: string
    missing_information: string[]
    next_steps: string[]
  } | null
}

function Investigation({ session, ticket, staff }: { session: Session; ticket: Ticket; staff?: boolean }) {
  const path = '/' + ticket.id
  const status = useQuery({
    queryKey: ['tickets', session.actor.id, ticket.id, 'investigation', ticket.row_version],
    queryFn: ({ signal }) => request<InvestigationData>(path + '/investigation', signal),
    retry: false,
    refetchInterval: 3000,
  })
  const confirmation = useCommand<Message>(session, path + '/messages')
  const suggestion = useCommand<Message>(session, path + '/messages')
  const suggestionWait = staff ? ticket.engineer_suggestion_wait : null
  const sourcePath = (source: string, version: number, chunk: string) =>
    '/api/v1/tickets' + path + '/evidence/' + encodeURIComponent(source) + '/' + version + '/' + chunk
  const result = status.data
  const guide = result?.guidance
  const wait = ticket.active_wait
  const canConfirm = wait?.kind === 'confirmation' && !!guide
  const sendConfirmation = (confirmed: boolean) => {
    if (!canConfirm) return
    confirmation.mutate({
      wait_id: wait.id, confirmed, audience: 'public',
      body: confirmed ? 'The cited steps resolved the issue.' : 'The issue continues after the cited steps.',
    })
  }
  const state = result?.state
  return <section className="panel ticket-conversation" aria-labelledby="investigation">
    <h2 id="investigation">{staff ? 'Investigation handoff' : 'Investigation'}</h2>
    {status.isPending && <p role="status">Loading investigation…</p>}
    {status.isError && <Failure error={status.error} retry={() => void status.refetch()} />}
    {!status.isError && result && <>
      <p role="status">{state === 'active' ? 'Reviewing your report.' :
        state === 'escalated' ? staff ? 'Handed to support.' : 'Sent to IT support' :
        state === 'needs_review' ? 'The guidance is no longer available. Support will review the ticket.' :
        state === 'waiting_for_confirmation' ? 'Check the suggested steps and tell us what happened.' :
        state === 'waiting_for_clarification' ? 'Waiting for your reply below.' :
        state === 'completed' ? 'Investigation complete.' : label(result.state)}</p>
      {staff && !!result.classification?.length && <div className="handoff-note">
        <h3>Classification history</h3>
        <ol>{result.classification.map((entry, index) => <li key={index}>
          <strong>{entry.step === 2 ? 'Intake' : entry.step ? 'After clarification' : 'Engineer review'}</strong>
          {' · '}{categories[entry.category as keyof typeof categories] ?? 'Unknown'} — {entry.confidence}
          <p className="ticket-body">{entry.reason}</p>
          {!!entry.references?.length && <p>Related tickets {entry.references.join(', ')}</p>}
        </li>)}</ol>
        {ticket.allowed_actions.includes('triage_override') &&
          <p>Use Update triage to confirm or correct the category and verify priority.</p>}
      </div>}
      {!staff && state === 'escalated' && <div className="handoff-note">
        <p>{result.handoff_message ?? 'The automated review could not provide a verified next step.'}</p>
        {ticket.status !== 'resolved' && ticket.status !== 'closed' && <p>Your ticket remains open. You can add details below and check this conversation for a reply.</p>}
      </div>}
      {guide && <>
        <h3>Suggested steps</h3>
        <p className="ticket-body">{guide.body}</p>
        <p><a className="text-link" href={sourcePath(guide.source_id, guide.version, guide.chunk_id)}>
          {guide.title}, version {guide.version}
        </a></p>
        {guide.supporting_citations?.map(source => <p key={source.chunk_id}>
          <a className="text-link" href={sourcePath(source.source_id, source.version, source.chunk_id)}>
            {source.title}, version {source.version}
          </a>
        </p>)}
      </>}
      {canConfirm && <>
        <p>{wait.question} Reply by {date(wait.deadline)}.</p>
        <button type="button" onClick={() => sendConfirmation(true)} disabled={confirmation.isPending}>Yes, resolved</button>
        <button type="button" onClick={() => sendConfirmation(false)} disabled={confirmation.isPending}>No, issue continues</button>
      </>}
      {suggestionWait && state === 'waiting_for_clarification' && <form className="ticket-form" onSubmit={event => {
        event.preventDefault()
        suggestion.mutate({
          wait_id: suggestionWait.id, audience: 'internal', body: new FormData(event.currentTarget).get('suggestion'),
        })
      }}>
        <label>Verified investigation suggestion
          <textarea name="suggestion" rows={3} required maxLength={2000}
            aria-describedby="suggestion-help" />
        </label>
        <p id="suggestion-help">Supply the verified service, exact error and conditions before {date(suggestionWait.deadline)}.</p>
        <button type="submit" disabled={suggestion.isPending}>Continue investigation</button>
        {suggestion.error && <Failure error={suggestion.error} />}
      </form>}
      {staff && state === 'escalated' && <>
        <p>Automation outcome <strong>{label(result.reason ?? 'insufficient evidence')}</strong></p>
        <p>Model decisions {result.decision_calls ?? 0}. Diagnostic reads {result.diagnostic_reads ?? 0}.</p>
        {result.handoff && <>
          <p>{result.handoff.rationale}</p>
          <p>AI confidence estimate (uncalibrated) {result.handoff.confidence.estimate ?? 'Unavailable'}</p>
          <h3>Actions and outcomes</h3>
          {result.handoff.actions.length ? <ul>{result.handoff.actions.map(action => <li key={action.step_key}>
            {label(action.step_key)}. {label(action.outcome)}.
          </li>)}</ul> : <p>No investigation steps were recorded.</p>}
          {result.handoff.observed_results.map(observation => <p key={`${observation.kind}-${observation.round_number ?? 1}`}>
            {label(observation.kind)}{observation.kind === 'clarification' && observation.round_number
              ? ` ${observation.round_number}` : ''}. {observation.confirmed === false ? 'Requester reported the issue continues.' :
              observation.confirmed === true ? 'Requester reported success.' : label(observation.outcome ?? 'pending')}.
          </p>)}
          <h3>Verified citations</h3>
          {result.handoff.verified_citations.length ? <ul>{result.handoff.verified_citations.map(citation =>
            <li key={citation.chunk_id}><a className="text-link"
              href={sourcePath(citation.source_id, citation.version, citation.chunk_id)}>
              {citation.title}, version {citation.version}
            </a></li>)}</ul> : <p>No current guidance citation was recorded.</p>}
          <h3>Missing information</h3>
          <ul>{result.handoff.missing_information.map(item => <li key={item}>{item}</li>)}</ul>
        </>}
        <h3>Potential historical matches</h3>
        {result.matches?.length ? <ul>{result.matches.map(match => <li key={match.id}>
          <a className="text-link" href={sourcePath(match.source_id, match.version, match.id)}>{match.title}</a>
          <p>{match.body}</p>
          <p>Observed outcome. {match.payload.observed_outcome}</p>
        </li>)}</ul> : <p>No eligible historical matches.</p>}
        {result.handoff && <>
          <h3>Next steps</h3>
          <ol>{result.handoff.next_steps.map(step => <li key={step}>{step}</li>)}</ol>
        </>}
      </>}
    </>}
    {suggestion.isSuccess && <p role="status">Suggestion submitted for investigation.</p>}
    {confirmation.error && <Failure error={confirmation.error} />}
    {confirmation.isSuccess && <p role="status">Outcome sent.</p>}
  </section>
}

export function TicketDetail({ session, staff }: { session: Session; staff?: boolean }) {
  const { id } = useParams()
  const query = useQuery({
    queryKey: ['tickets', session.actor.id, id],
    queryFn: ({ signal }) => request<Ticket>('/' + id, signal), retry: false,
    refetchInterval: query => query.state.data &&
      ['submitted', 'awaiting_employee', 'in_progress'].includes(query.state.data.status) ? 3000 : false,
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
      <span className="ticket-badge">{staff && ticket.status === 'awaiting_employee' ? 'Waiting for employee' : ticketStatus(ticket.status)}</span>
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
          {ticket.public_outcome && <><h3>Resolution</h3><p className="ticket-body">{ticket.public_outcome}</p>
            {ticket.engineer_outcome && <EngineerOutcome session={session} ticket={ticket.id}
              version={ticket.row_version} outcome={ticket.engineer_outcome} staff={staff} />}
          </>}
        </section>
        {ticket.has_investigation && <Investigation session={session} ticket={ticket} staff={staff} />}
        {staff && ticket.queue_id && <RelatedHistory key={ticket.id} session={session} ticket={ticket.id} />}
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
          payload={data => ({ action: name, ...(name === 'resolve' ? {
            outcome: data.get('outcome'), verified_root_cause: data.get('root_cause') || null,
          } : {}) })}>
          {name === 'resolve' && <>
            <label>Public resolution<textarea name="outcome" required maxLength={8000} /></label>
            <label>Verified root cause (optional)<textarea name="root_cause" maxLength={8000} /></label>
          </>}
        </TicketAction>)}
      </div>
    </div>
  </>
}
