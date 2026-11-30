import type { Metadata } from 'next'
import { CallRoute } from '@/components/routes'

export const metadata: Metadata = { title: 'Voice call' }

type Props = { searchParams: Promise<{ patient?: string }> }

// /call?patient=PT-30002 opens the dialer with that patient selected.
export default async function CallPage({ searchParams }: Props) {
  const { patient } = await searchParams
  return <CallRoute patient={patient} />
}
