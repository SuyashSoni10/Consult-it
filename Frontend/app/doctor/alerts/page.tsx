import type { Metadata } from 'next'
import { AlertsRoute } from '@/components/routes'

export const metadata: Metadata = { title: 'Live escalations' }

export default function AlertsPage() {
  return <AlertsRoute />
}
