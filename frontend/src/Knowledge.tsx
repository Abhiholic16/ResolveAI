import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { Session } from './session'

type Article = { source_id: string; version: number; title: string; category: string; current: boolean; revoked_at: string | null; content: string }
type Section = { id: string; heading: string; paragraphs: string[]; applicability?: unknown }
type Document = { title: string; category?: string; sections?: Section[] }
type Draft = {
  id: string; status: string; revision: number; source_id: string; base_version: number | null
  document: Document; previous_content?: string; ticket_id?: string; reference?: string
}
type Workspace = { articles: Article[]; drafts: Draft[] }

async function call<T>(session: Session, path: string, body?: object): Promise<T> {
  const response = await fetch('/api/v1/knowledge' + path, body && {
    method: 'POST', body: JSON.stringify(body), headers: {
      'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token,
    },
  })
  const result = await response.json()
  if (!response.ok) throw new Error(result.message ?? 'Knowledge request failed.')
  return result
}

export function EngineerOutcome({ session, ticket, version, outcome, staff }: {
  session: Session; ticket: string; version: number; outcome: string; staff?: boolean
}) {
  const client = useQueryClient()
  const command = useMutation({
    mutationFn: (confirmed: boolean) => call(session, '/tickets/' + ticket + '/confirmation', {
      confirmed, expected_version: version,
    }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['tickets'] }),
  })
  if (outcome === 'reopened') return null
  return <div className="knowledge-outcome">
    <p>{outcome === 'confirmed' ? 'Employee confirmed this resolution.' :
      outcome === 'unsuccessful' ? 'Employee reported that the issue continues.' :
      staff ? 'Awaiting employee confirmation.' : 'Did the engineer’s resolution fix the issue?'}</p>
    {!staff && outcome === 'unconfirmed' && <div className="knowledge-actions">
      <button type="button" onClick={() => command.mutate(true)} disabled={command.isPending}>Yes, it worked</button>
      <button type="button" onClick={() => command.mutate(false)} disabled={command.isPending}>No, issue continues</button>
    </div>}
    {command.error && <p role="alert">{command.error.message}</p>}
  </div>
}

const manualDocument: Document = {
  title: '', category: 'connectivity', sections: [{
    id: 'guidance', heading: 'Symptoms and troubleshooting', paragraphs: [''],
    applicability: {
      service: ['Affected service'], required: [{ kind: 'symptom', alternatives: ['Observed symptom'] }],
      excluded: [], authority: 'service_owner', risk: 'read_only', confirmation: 'employee',
    },
  }],
}

function KnowledgeEditor({ document, onSubmit, saving, submitLabel }: {
  document: Document; onSubmit: (draft: Document) => void; saving: boolean; submitLabel: string
}) {
  const [title, setTitle] = useState(document.title)
  const [category, setCategory] = useState(document.category ?? 'unknown')
  const [sections, setSections] = useState(JSON.stringify(document.sections ?? [], null, 2))
  const [error, setError] = useState('')
  return <form className="knowledge-editor" onSubmit={event => {
    event.preventDefault()
    try {
      const parsed: Section[] = JSON.parse(sections)
      if (!Array.isArray(parsed)) throw new Error()
      setError('')
      onSubmit({ title, category, sections: parsed })
    } catch {
      setError('Enter a valid JSON list of sections with their applicability conditions.')
    }
  }}>
    <label>Article title<input value={title} onChange={event => setTitle(event.target.value)} required maxLength={240} /></label>
    <label>Category<select value={category} onChange={event => setCategory(event.target.value)}>
      <option value="connectivity">Connectivity</option>
      <option value="identity_access">Identity and access</option>
      <option value="email_collaboration">Email and collaboration</option>
      <option value="software_apps">Software and applications</option>
      <option value="unknown">Unclassified</option>
    </select></label>
    <label>Sections and applicability<textarea value={sections} onChange={event => setSections(event.target.value)}
      rows={14} spellCheck={false} required /></label>
    {error && <p role="alert">{error}</p>}
    <button className="primary" disabled={saving}>{submitLabel}</button>
  </form>
}

export function Knowledge({ session }: { session: Session }) {
  const client = useQueryClient()
  const [search, setSearch] = useState('')
  const [section, setSection] = useState('review')
  const [selected, setSelected] = useState('')
  const [filter, setFilter] = useState('all')
  const [manual, setManual] = useState<Article | true | null>(null)
  const workspace = useQuery({
    queryKey: ['knowledge', session.actor.id, search],
    queryFn: () => call<Workspace>(session, '?query=' + encodeURIComponent(search)),
    refetchInterval: 3500,
  })
  const command = useMutation({
    mutationFn: ({ path, payload }: { path: string; payload: object }) => call(session, path, payload),
    onSuccess: (_, value) => {
      if (value.path.startsWith('?') || value.path === '') setManual(null)
      return client.invalidateQueries({ queryKey: ['knowledge', session.actor.id] })
    },
  })
  const drafts = workspace.data?.drafts ?? []
  const active = drafts.find(item => item.id === selected)
  const change = (item: Draft, action: string, document?: Document) =>
    command.mutate({ path: '/' + item.id, payload: { revision: item.revision, action, document } })
  return <>
    <section className="intro knowledge-intro">
      <div><h1>Knowledge management</h1><p>Review suggestions, publish approved procedures, and manage article versions.</p></div>
      <button className="primary" onClick={() => { setManual(true); setSection('articles') }}>Create article</button>
    </section>
    <div className="knowledge-toolbar">
      <div className="knowledge-actions" aria-label="Knowledge views">
        <button aria-pressed={section === 'review'} onClick={() => setSection('review')}>Review queue</button>
        <button aria-pressed={section === 'articles'} onClick={() => setSection('articles')}>Articles and versions</button>
      </div>
      <label>Search knowledge<input value={search} onChange={event => setSearch(event.target.value)} /></label>
    </div>
    {workspace.isPending && <p role="status">Loading knowledge…</p>}
    {workspace.error && <p role="alert">{workspace.error.message}</p>}
    {command.error && <p role="alert">{command.error.message}</p>}
    {section === 'review' && <div className="knowledge-columns">
      <section className="panel knowledge-panel">
        <h2>Review queue</h2>
        <label>Status<select value={filter} onChange={event => setFilter(event.target.value)}>
          {['all', 'draft', 'indexing', 'published', 'rejected', 'withdrawn', 'superseded', 'associated'].map(value =>
            <option key={value}>{value}</option>)}
        </select></label>
        <ul className="knowledge-list">{drafts.filter(item => filter === 'all' || item.status === filter).map(item =>
          <li key={item.id}><button aria-pressed={selected === item.id} onClick={() => { setSelected(item.id); command.reset() }}>
            {item.document.title}<small>{item.status}</small>
          </button></li>)}</ul>
        {!drafts.length && <p>No knowledge drafts found.</p>}
      </section>
      <section className="panel knowledge-panel">
        {active ? <>
          <h2>{active.document.title}</h2>
          <p>Status <strong>{active.status}</strong></p>
          {active.ticket_id && <p><Link to={'/queues/' + active.ticket_id}>Source ticket {active.reference}</Link></p>}
          {active.status === 'draft' && <div className={active.previous_content ? 'knowledge-compare' : ''}>
            {active.previous_content && <section><h3>Existing article</h3><p>{active.previous_content}</p></section>}
            <section><h3>Proposed article</h3>
              <KnowledgeEditor key={active.id + active.revision} document={active.document}
                onSubmit={document => change(active, 'save', document)} submitLabel="Save draft" saving={command.isPending} />
            </section>
          </div>}
          {active.status !== 'draft' && active.document.sections?.map(item => <section key={item.id}>
            <h3>{item.heading}</h3>{item.paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}
          </section>)}
          <div className="knowledge-actions">
            {active.status === 'draft' && <>
              <button className="primary" disabled={command.isPending} onClick={() => change(active, 'approve')}>Approve saved draft</button>
              <button disabled={command.isPending} onClick={() => change(active, 'reject')}>Reject draft</button>
            </>}
            {['published', 'indexing'].includes(active.status) &&
              <button disabled={command.isPending} onClick={() => change(active, 'withdraw')}>Withdraw version</button>}
          </div>
        </> : <p>Select a draft to review its content and source.</p>}
      </section>
    </div>}
    {section === 'articles' && <>
      {manual && <section className="panel knowledge-panel"><h2>{manual === true ? 'New article draft' : 'Propose article update'}</h2>
        <KnowledgeEditor key={manual === true ? 'manual' : manual.source_id}
          document={manual === true ? manualDocument : {
            ...manualDocument, title: manual.title, category: manual.category,
            sections: [{ id: 'guidance', heading: 'Guidance', paragraphs: [manual.content] }],
          }}
          saving={command.isPending} submitLabel="Create draft" onSubmit={document => command.mutate({
            path: manual === true ? '' : '?source_id=' + encodeURIComponent(manual.source_id), payload: document,
          })} />
        <button onClick={() => setManual(null)}>Cancel</button>
      </section>}
      <section className="panel knowledge-panel"><h2>Published articles and versions</h2>
        <ul className="knowledge-list">{workspace.data?.articles.map(item => <li key={item.source_id + item.version}>
          <details><summary>{item.title} · Version {item.version} · {item.revoked_at ? 'Withdrawn' : item.current ? 'Current' : 'Inactive'}</summary>
            <p>{item.content}</p>
            {item.current && <button onClick={() => setManual(item)}>Propose update</button>}
          </details>
        </li>)}</ul>
      </section>
    </>}
  </>
}

type HistoricalMatch = {
  id: string; source_id: string; version: number; title: string; body: string
  payload: { observed_outcome?: string; resolution?: string }
}

export function RelatedHistory({ session, ticket }: { session: Session; ticket: string }) {
  const history = useQuery({
    queryKey: ['knowledge', session.actor.id, ticket, 'history'], enabled: false,
    queryFn: () => call<{ cases: HistoricalMatch[] }>(session, '/tickets/' + ticket + '/history'),
  })
  return <section className="panel knowledge-panel">
    <h2>Related resolved tickets</h2>
    <p>Historical reports can inform your investigation. They require independent verification.</p>
    <button type="button" disabled={history.isFetching} onClick={() => void history.refetch()}>
      {history.isFetching ? 'Searching…' : 'Search related tickets'}
    </button>
    {history.error && <p role="alert">{history.error.message}</p>}
    {history.data && !history.data.cases.length && <p>No related cases are available in this queue.</p>}
    {history.data?.cases.map(item => <article key={item.id}>
      <h3><a href={`/api/v1/tickets/${ticket}/evidence/${encodeURIComponent(item.source_id)}/${item.version}/${item.id}`}>
        {item.title}</a></h3>
      <p>{item.body}</p>
      <p>Recorded outcome <strong>{item.payload.observed_outcome}</strong></p>
      {item.payload.resolution && <p>{item.payload.resolution}</p>}
    </article>)}
  </section>
}
