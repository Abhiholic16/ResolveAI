import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { expect, test, vi } from 'vitest'
import { App } from './App'

function renderRoute(path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
    </QueryClientProvider>,
  )
}

function response(status: number, body: string) {
  return new Response(JSON.stringify({ status: body }), { status })
}

test('announces loading and readiness from the same-origin API', async () => {
  const fetchStatus = vi.fn().mockResolvedValue(response(200, 'ready'))
  vi.stubGlobal('fetch', fetchStatus)
  renderRoute()
  expect(screen.getByRole('status')).toHaveTextContent('Checking services')
  expect(await screen.findByText('Operational')).toBeInTheDocument()
  expect(fetchStatus).toHaveBeenCalledWith('/api/v1/ready', expect.objectContaining({ signal: expect.anything() }))
})

test('recovers from a network error after the user rechecks', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockRejectedValueOnce(new Error('network error'))
    .mockResolvedValueOnce(response(200, 'ready')))
  renderRoute('/status')
  expect(await screen.findByText('Status check failed')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Recheck' }))
  expect(await screen.findByText('Operational')).toBeInTheDocument()
})

test('renders 503 as temporarily unavailable', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(503, 'unavailable')))
  renderRoute('/status')
  expect(await screen.findByText('Temporarily unavailable')).toBeInTheDocument()
})

test('opens a tickets deep link and focuses content on navigation', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(200, 'ready')))
  renderRoute('/tickets')
  expect(screen.getByRole('heading', { name: 'Ticket intake is coming later' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Tickets' })).toHaveAttribute('aria-current', 'page')
  await userEvent.click(screen.getByRole('link', { name: 'System status' }))
  expect(screen.getByRole('main')).toHaveFocus()
  expect(screen.getByRole('heading', { name: 'System status' })).toBeInTheDocument()
})

test('offers a route back from unknown URLs', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(200, 'ready')))
  renderRoute('/unknown')
  expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('link', { name: 'Return to overview' }))
  expect(screen.getByRole('heading', { name: 'Workspace overview' })).toBeInTheDocument()
  expect(await screen.findByText('Operational')).toBeInTheDocument()
})
