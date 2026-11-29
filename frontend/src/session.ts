export interface Grant {
  capability: string
  queue_id: string | null
  queue_name: string | null
}

export interface Session {
  actor: {
    id: string
    organization_id: string
    display_name: string
    role: 'employee' | 'engineer' | 'admin'
  }
  grants: Grant[]
  csrf_token: string
}

export class SessionError extends Error {
  constructor(readonly status: number, message: string) {
    super(message)
  }
}

export async function sessionRequest(method = 'GET', csrf?: string, credentials?: {
  login: string
  password: string
}, signal?: AbortSignal): Promise<Session | null> {
  const response = await fetch('/api/v1/session', {
    method, signal,
    headers: {
      ...(credentials && { 'Content-Type': 'application/json' }),
      ...(csrf && { 'X-CSRF-Token': csrf }),
    },
    body: credentials ? JSON.stringify(credentials) : undefined,
  })
  if (response.status === 204 || (response.status === 401 && method !== 'POST')) return null
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new SessionError(response.status, error?.message ?? 'Request failed. Try again.')
  }
  return response.json()
}
