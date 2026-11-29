import { useQuery } from '@tanstack/react-query'

type Readiness = 'ready' | 'unavailable'

async function fetchReadiness(signal: AbortSignal): Promise<Readiness> {
  const response = await fetch('/api/v1/ready', { signal })
  const body = await response.json()
  if (response.ok && body?.status === 'ready') return 'ready'
  if (response.status === 503 && body?.status === 'unavailable') return 'unavailable'
  throw new Error('Could not read the service status')
}

export function useReadiness() {
  return useQuery({
    queryKey: ['readiness'],
    queryFn: ({ signal }) => fetchReadiness(signal),
  })
}
