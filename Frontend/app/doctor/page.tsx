import type { Metadata } from 'next'
import { PatientsRoute } from '@/components/routes'

export const metadata: Metadata = { title: 'Patients' }

export default function PatientsPage() {
  return <PatientsRoute />
}
