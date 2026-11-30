import type { Metadata } from 'next'
import { CaseRoute } from '@/components/routes'

type Props = { params: Promise<{ code: string }> }

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { code } = await params
  return { title: decodeURIComponent(code) }
}

export default async function PatientCasePage({ params }: Props) {
  const { code } = await params
  return <CaseRoute code={decodeURIComponent(code)} />
}
