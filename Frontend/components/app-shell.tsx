'use client'

import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { AlertTriangle, HeartPulse, Phone, Sparkles, Stethoscope, UserRound } from 'lucide-react'
import {
  getCapabilities,
  listCalls,
  listEscalations,
  listPatients,
  updateEscalation,
} from '@/lib/api/consult-it'
import type { CallSummary, Capabilities, EscalationView, PatientSummary, SpeechMode } from '@/types/care'

/** Data shared by every page. Lives in the root layout, so it survives navigation. */
interface AppState {
  capabilities: Capabilities | null
  patients: PatientSummary[]
  calls: CallSummary[]
  escalations: EscalationView[]
  loadingList: boolean
  backendError: string | null
  speechMode: SpeechMode
  setSpeechMode: (mode: SpeechMode) => void
  /** Patient preselected in the patient app and the call simulator. */
  loginCode: string
  setLoginCode: (code: string) => void
  refreshDashboard: () => Promise<void>
  updateEscalationAndRefresh: (escalationId: string, action: 'acknowledge' | 'resolve') => Promise<void>
}

const AppContext = createContext<AppState | null>(null)

export function useApp(): AppState {
  const ctx = useContext(AppContext)
  if (!ctx) throw new Error('useApp must be used inside <AppShell>')
  return ctx
}

export const ROUTES = {
  doctor: '/doctor',
  enrol: '/doctor/enrol',
  alerts: '/doctor/alerts',
  patientCase: (code: string) => `/doctor/patients/${encodeURIComponent(code)}`,
  patientApp: '/patient',
  call: (code?: string) => (code ? `/call?patient=${encodeURIComponent(code)}` : '/call'),
}

const MODES = [
  { href: ROUTES.doctor, match: '/doctor', icon: Stethoscope, label: 'Doctor Dashboard', hint: '(Desktop)' },
  { href: ROUTES.patientApp, match: '/patient', icon: UserRound, label: 'Patient App', hint: '(Mobile-First)' },
  { href: ROUTES.call(), match: '/call', icon: Phone, label: 'Voice Call', hint: '(Helpline)' },
]

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const router = useRouter()

  const [capabilities, setCapabilities] = useState<Capabilities | null>(null)
  const [speechMode, setSpeechMode] = useState<SpeechMode>('browser')
  const [patients, setPatients] = useState<PatientSummary[]>([])
  const [calls, setCalls] = useState<CallSummary[]>([])
  const [escalations, setEscalations] = useState<EscalationView[]>([])
  const [loadingList, setLoadingList] = useState(true)
  const [backendError, setBackendError] = useState<string | null>(null)
  const [loginCode, setLoginCode] = useState('PT-20481')

  const refreshDashboard = useCallback(async () => {
    setLoadingList(true)
    setBackendError(null)
    try {
      const [caps, pts, cls, escs] = await Promise.all([
        getCapabilities(),
        listPatients(),
        listCalls(20),
        listEscalations('open'),
      ])
      setCapabilities(caps)
      setPatients(pts)
      setCalls(cls)
      setEscalations(escs)
      setSpeechMode((prev) => (caps.speech_ready && prev === 'browser' ? 'gnani' : prev))
      if (pts.length > 0) {
        setLoginCode((prev) => (prev && pts.some((p) => p.code === prev) ? prev : pts[0].code))
      }
    } catch (err) {
      setBackendError(
        err instanceof Error
          ? err.message
          : 'Cannot connect to Consult-it backend. Start FastAPI (`uv run fastapi dev` or `docker compose up`).',
      )
    } finally {
      setLoadingList(false)
    }
  }, [])

  useEffect(() => {
    void refreshDashboard()
  }, [refreshDashboard])

  const updateEscalationAndRefresh = useCallback(
    async (escalationId: string, action: 'acknowledge' | 'resolve') => {
      await updateEscalation(escalationId, action)
      await refreshDashboard()
    },
    [refreshDashboard],
  )

  const pickDemoPatient = (code: string) => {
    setLoginCode(code)
    // On a patient's case page, jump to the picked patient; elsewhere just preselect them.
    if (pathname.startsWith('/doctor/patients/')) router.push(ROUTES.patientCase(code))
  }

  const value: AppState = {
    capabilities,
    patients,
    calls,
    escalations,
    loadingList,
    backendError,
    speechMode,
    setSpeechMode,
    loginCode,
    setLoginCode,
    refreshDashboard,
    updateEscalationAndRefresh,
  }

  return (
    <AppContext.Provider value={value}>
      <div className="app-shell">
        <header className="prototype-bar">
          <Link href="/" className="prototype-brand">
            <span className="brand-mark">
              <HeartPulse size={17} />
            </span>
            <strong>{capabilities?.hospital_name ?? 'Consult-it'}</strong>
            <span className="prototype-label">CONNECTED POC</span>
          </Link>

          <nav className="mode-switch" aria-label="Application mode">
            {MODES.map(({ href, match, icon: Icon, label, hint }) => {
              const active = pathname === match || pathname.startsWith(`${match}/`)
              return (
                <Link key={match} href={href} className={active ? 'selected' : ''} aria-current={active ? 'page' : undefined}>
                  <Icon size={15} /> {label} <span className="desktop-label">{hint}</span>
                </Link>
              )
            })}
          </nav>

          <div className="quick-fill" tabIndex={0}>
            <Sparkles size={14} />
            <span>Demo Patients ({patients.length})</span>
            <div className="quick-pop">
              {patients.length === 0 ? (
                <button type="button" onClick={() => void refreshDashboard()}>
                  Refresh from backend
                </button>
              ) : (
                patients.map((p) => (
                  <button key={p.code} type="button" onClick={() => pickDemoPatient(p.code)}>
                    {p.name}: {p.code}
                  </button>
                ))
              )}
            </div>
          </div>
        </header>

        {backendError && (
          <div className="inline-error-box" style={{ margin: '10px 18px 0', display: 'flex', alignItems: 'center', gap: 10 }}>
            <AlertTriangle size={16} />
            <span style={{ flex: 1 }}>{backendError}</span>
            <button className="button button-outline small-button" onClick={() => void refreshDashboard()}>
              Retry
            </button>
          </div>
        )}

        {!backendError && capabilities && (!capabilities.llm_ready || !capabilities.speech_ready) && (
          <div className="inline-note-box" style={{ margin: '10px 18px 0', fontSize: 13 }}>
            {!capabilities.llm_ready && (
              <div>
                <strong>LLM API key missing ({capabilities.llm_provider}):</strong> the voice agent will reply with a
                &ldquo;not set up yet&rdquo; safety message until configured in <code>.env</code>.
              </div>
            )}
            {!capabilities.speech_ready && (
              <div>
                <strong>GNANI_API_KEY not set:</strong> using Browser Speech / text mode (set <code>GNANI_API_KEY</code>{' '}
                in <code>.env</code> to enable Gnani STT &amp; TTS).
              </div>
            )}
          </div>
        )}

        {children}
      </div>
    </AppContext.Provider>
  )
}
