'use client'

/**
 * One client component per page. The `app/.../page.tsx` files stay server components (so they can
 * set page titles and read URL params) and render these.
 */

import { useCallback, useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { ROUTES, useApp } from '@/components/app-shell'
import { CaseDetailView } from '@/components/doctor/CaseDetailView'
import { useDoctor } from '@/components/doctor/DoctorShell'
import { LiveAlertsView } from '@/components/doctor/LiveAlertsView'
import { NewConsultationView } from '@/components/doctor/NewConsultationView'
import { PatientsListView } from '@/components/doctor/PatientsListView'
import { PatientAppView } from '@/components/patient/PatientAppView'
import { VoiceCallView } from '@/components/patient/VoiceCallView'
import { getPatient } from '@/lib/api/consult-it'
import type { PatientDetail } from '@/types/care'

export function PatientsRoute() {
  const { patients, calls, escalations, loadingList, refreshDashboard } = useApp()
  const { query, filter, setFilter, voiceNotice, setVoiceNotice } = useDoctor()
  const router = useRouter()
  return (
    <PatientsListView
      patients={patients}
      calls={calls}
      escalations={escalations}
      loading={loadingList}
      filter={filter}
      setFilter={setFilter}
      query={query}
      voiceNotice={voiceNotice}
      onDismissVoice={() => setVoiceNotice('')}
      onRefresh={() => void refreshDashboard()}
      onOpenCase={(code) => router.push(ROUTES.patientCase(code))}
      onNewConsultation={() => router.push(ROUTES.enrol)}
    />
  )
}

export function EnrolRoute() {
  const { refreshDashboard, setLoginCode } = useApp()
  const router = useRouter()
  return (
    <NewConsultationView
      onBack={() => router.push(ROUTES.doctor)}
      onEnrolled={async (code) => {
        await refreshDashboard()
        setLoginCode(code)
      }}
      onOpenPatient={(code) => router.push(ROUTES.patientCase(code))}
    />
  )
}

export function AlertsRoute() {
  const { escalations, updateEscalationAndRefresh } = useApp()
  const router = useRouter()
  return (
    <LiveAlertsView
      escalations={escalations}
      onOpenCase={(code) => router.push(ROUTES.patientCase(code))}
      onUpdateEscalation={updateEscalationAndRefresh}
    />
  )
}

export function CaseRoute({ code }: { code: string }) {
  const { updateEscalationAndRefresh, setLoginCode } = useApp()
  const router = useRouter()
  const [detail, setDetail] = useState<PatientDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setDetail(await getPatient(code))
    } catch (err) {
      setDetail(null)
      setError(err instanceof Error ? err.message : 'Unable to load patient details')
    } finally {
      setLoading(false)
    }
  }, [code])

  useEffect(() => {
    void load()
    setLoginCode(code) // the patient app and call simulator open on the case being viewed
  }, [code, load, setLoginCode])

  return (
    <CaseDetailView
      patient={detail}
      loading={loading}
      error={error}
      onBack={() => router.push(ROUTES.doctor)}
      onRefresh={() => void load()}
      onUpdateEscalation={async (id, action) => {
        await updateEscalationAndRefresh(id, action)
        await load()
      }}
    />
  )
}

export function PatientAppRoute({ patient }: { patient?: string }) {
  const { patients, capabilities, speechMode, loginCode, setLoginCode, refreshDashboard } = useApp()
  const router = useRouter()

  useEffect(() => {
    if (patient) setLoginCode(patient)
  }, [patient, setLoginCode])

  return (
    <PatientAppView
      patients={patients}
      capabilities={capabilities}
      speechMode={speechMode}
      loginCode={loginCode}
      setLoginCode={setLoginCode}
      onSwitchToCallMode={() => router.push(ROUTES.call(loginCode))}
      onCallEnded={() => void refreshDashboard()}
    />
  )
}

export function CallRoute({ patient }: { patient?: string }) {
  const { patients, capabilities, speechMode, setSpeechMode, loginCode, refreshDashboard } = useApp()
  return (
    <VoiceCallView
      patients={patients}
      capabilities={capabilities}
      speechMode={speechMode}
      onSpeechModeChange={setSpeechMode}
      initialPatientCode={patient ?? loginCode}
      onCallEnded={() => void refreshDashboard()}
    />
  )
}
