import type { Metadata } from 'next'
import { EnrolRoute } from '@/components/routes'

export const metadata: Metadata = { title: 'Enrol patient' }

export default function EnrolPage() {
  return <EnrolRoute />
}
