import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { expect, test, vi } from 'vitest'
import { TicketCreate } from './Tickets'
import type { Session } from './session'

const session: Session = {
  actor: { id: 'employee', organization_id: 'demo', display_name: 'Morgan Lee', role: 'employee' },
  grants: [], csrf_token: 'employee-csrf',
}

test('preserves intake fields and reuses the key after an ambiguous failure', async () => {
  const fetch = vi.fn()
    .mockRejectedValueOnce(new Error('Connection interrupted'))
    .mockResolvedValueOnce(new Response(JSON.stringify({ id: 'returned-ticket' }), { status: 201 }))
  vi.stubGlobal('fetch', fetch)
  const user = userEvent.setup()
  render(<QueryClientProvider client={new QueryClient()}>
    <MemoryRouter initialEntries={['/tickets/new']}><Routes>
      <Route path="/tickets/new" element={<TicketCreate session={session} />} />
      <Route path="/tickets/:id" element={<h1>Ticket saved</h1>} />
    </Routes></MemoryRouter>
  </QueryClientProvider>)
  await user.type(screen.getByLabelText('Summary'), 'Synthetic ticket')
  await user.type(screen.getByLabelText('Description'), 'VPN disconnects')
  await user.selectOptions(screen.getByLabelText('Reported impact'), 'team')
  await user.click(screen.getByRole('button', { name: 'Submit ticket' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Connection interrupted')
  expect(screen.getByLabelText('Summary')).toHaveValue('Synthetic ticket')
  await user.click(screen.getByRole('button', { name: 'Submit ticket' }))
  expect(await screen.findByRole('heading', { name: 'Ticket saved' })).toBeVisible()
  expect(fetch.mock.calls[0][1].headers['Idempotency-Key']).toBe(fetch.mock.calls[1][1].headers['Idempotency-Key'])
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({
    summary: 'Synthetic ticket', description: 'VPN disconnects', reported_impact: 'team',
  })
})
