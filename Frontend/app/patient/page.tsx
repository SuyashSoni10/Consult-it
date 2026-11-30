import type { Metadata } from 'next'
import { PatientAppRoute } from '@/components/routes'

export const metadata: Metadata = { title: 'Patient app' }

type Props = { searchParams: Promise<{ patient?: string }> }

// /patient?patient=PT-30002 opens the app with that patient ID filled in.
export default async function PatientAppPage({ searchParams }: Props) {
  const { patient } = await searchParams
  return <PatientAppRoute patient={patient} />
}
