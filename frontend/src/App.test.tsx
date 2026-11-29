import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { expect, test, vi } from 'vitest'
import { App } from './App'
import type { Session } from './session'

const employee: Session = {
  actor: { id: 'employee', organization_id: 'demo', display_name: 'Morgan Lee', role: 'employee' },
  grants: [], csrf_token: 'employee-csrf',
}

function renderRoute(path = '/', session: Session | null = null, readiness = vi.fn().mockResolvedValue(json(200, { status: 'ready' }))) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const request = vi.fn((url: string, options?: RequestInit) => {
    if (url === '/api/v1/tickets?') return Promise.resolve(json(200, { items: [], next_cursor: null }))
    if (url === '/api/v1/ready') return readiness(url, options)
    return Promise.resolve(json(session ? 200 : 401, session))
  })
  vi.stubGlobal('fetch', request)
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
    </QueryClientProvider>,
  )
  return { client, request }
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status })
}

test('announces loading and readiness from the same-origin API', async () => {
  const status = vi.fn().mockResolvedValue(json(200, { status: 'ready' }))
  renderRoute('/status', null, status)
  expect(screen.getByRole('status')).toHaveTextContent('Checking services')
  expect(await screen.findByText('Operational')).toBeInTheDocument()
  expect(status).toHaveBeenCalledWith('/api/v1/ready', expect.objectContaining({ signal: expect.anything() }))
})

test('recovers from a network error after the user rechecks', async () => {
  renderRoute('/status', null, vi.fn().mockRejectedValueOnce(new Error('network error'))
    .mockResolvedValueOnce(json(200, { status: 'ready' })))
  expect(await screen.findByText('Status check failed')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Recheck' }))
  expect(await screen.findByText('Operational')).toBeInTheDocument()
})

test('renders 503 as temporarily unavailable', async () => {
  renderRoute('/status', null, vi.fn().mockResolvedValue(json(503, { status: 'unavailable' })))
  expect(await screen.findByText('Temporarily unavailable')).toBeInTheDocument()
})

test('opens an authorized tickets deep link and focuses content on navigation', async () => {
  renderRoute('/tickets', employee)
  expect(await screen.findByRole('heading', { name: 'No tickets to show' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'My tickets' })).toHaveAttribute('aria-current', 'page')
  await userEvent.click(screen.getByRole('link', { name: 'System status' }))
  expect(screen.getByRole('main')).toHaveFocus()
})

test('offers a route back from unknown URLs', async () => {
  renderRoute('/unknown', employee)
  expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('link', { name: 'Return to overview' }))
  expect(screen.getByRole('heading', { name: 'Workspace overview' })).toBeInTheDocument()
})

test('restores an anonymous deep link after login and clears cache on login and logout', async () => {
  const { client, request } = renderRoute('/tickets')
  const user = userEvent.setup()
  await screen.findByRole('heading', { name: 'Sign in to ResolveAI' })
  client.setQueryData(['other-identity'], 'private')
  request.mockResolvedValueOnce(json(401, { message: 'The login or password is incorrect.' }))
  await user.type(screen.getByLabelText('Login'), 'employee')
  await user.type(screen.getByLabelText('Password'), 'fixture-input')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The login or password is incorrect.')
  request.mockResolvedValueOnce(json(200, employee))
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('heading', { name: 'My tickets' })).toBeInTheDocument()
  expect(client.getQueryData(['other-identity'])).toBeUndefined()
  client.setQueryData(['employee-data'], 'private')
  request.mockResolvedValueOnce(new Response(null, { status: 204 }))
  await user.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('heading', { name: 'Sign in to ResolveAI' })).toBeInTheDocument()
  expect(client.getQueryData(['employee-data'])).toBeUndefined()
  expect(request).toHaveBeenLastCalledWith('/api/v1/session', expect.objectContaining({
    method: 'DELETE', headers: { 'X-CSRF-Token': 'employee-csrf' },
  }))
})

test.each(['/operations', '/OPERATIONS/', '/%6fperations'])('denies direct access to %s and hides unauthorized navigation', async (path) => {
  renderRoute(path, employee)
  expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Operations' })).not.toBeInTheDocument()
})

test('clears cached data and denies a previously visible page when a grant is removed', async () => {
  const admin: Session = {
    ...employee,
    actor: { ...employee.actor, id: 'admin', role: 'admin' },
    grants: [{ capability: 'operations.read', queue_id: null, queue_name: null }],
  }
  const { client, request } = renderRoute('/operations', admin)
  expect(await screen.findByRole('heading', { name: 'Operations' })).toBeInTheDocument()
  client.setQueryData(['restricted'], 'private')
  request.mockResolvedValueOnce(json(200, { ...admin, grants: [] }))
  void client.invalidateQueries({ queryKey: ['session'] })
  expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
  await waitFor(() => expect(client.getQueryData(['restricted'])).toBeUndefined())
})
