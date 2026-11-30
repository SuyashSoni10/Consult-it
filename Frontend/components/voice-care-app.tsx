'use client'

import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  Bell,
  ChevronRight,
  HeartPulse,
  ListChecks,
  Mic,
  Phone,
  Plus,
  Search,
  Sparkles,
  Stethoscope,
  UserRound,
  Users,
  X,
} from 'lucide-react'
import { CaseDetailView } from '@/components/doctor/CaseDetailView'
import { LiveAlertsView } from '@/components/doctor/LiveAlertsView'
import { NewConsultationView } from '@/components/doctor/NewConsultationView'
import { PatientsListView } from '@/components/doctor/PatientsListView'
import { PatientAppView } from '@/components/patient/PatientAppView'
import { VoiceCallView } from '@/components/patient/VoiceCallView'
import { useVoiceCapture } from '@/hooks/useVoiceCapture'
import {
  getCapabilities,
  getPatient,
  listCalls,
  listEscalations,
  listPatients,
  updateEscalation,
} from '@/lib/api/consult-it'
import type {
  AppMode,
  CallSummary,
  Capabilities,
  DoctorView,
  EscalationView,
  PatientDetail,
  PatientSummary,
  SpeechMode,
} from '@/types/care'

export default function VoiceCareApp() {
  const [mode, setMode] = useState<AppMode>('doctor')
  const [doctorView, setDoctorView] = useState<DoctorView>('patients')

  const [capabilities, setCapabilities] = useState<Capabilities | null>(null)
  const [speechMode, setSpeechMode] = useState<SpeechMode>('browser')
  const [patients, setPatients] = useState<PatientSummary[]>([])
  const [calls, setCalls] = useState<CallSummary[]>([])
  const [escalations, setEscalations] = useState<EscalationView[]>([])
  const [selectedCode, setSelectedCode] = useState<string>('')
  const [selectedDetail, setSelectedDetail] = useState<PatientDetail | null>(null)

  const [loadingList, setLoadingList] = useState(true)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [backendError, setBackendError] = useState<string | null>(null)
  const [detailError, setDetailError] = useState<string | null>(null)

  const [filter, setFilter] = useState('All')
  const [query, setQuery] = useState('')
  const [voiceNotice, setVoiceNotice] = useState('')
  const [mobileNav, setMobileNav] = useState(false)
  const [loginCode, setLoginCode] = useState('PT-20481')

  const doctorVoice = useVoiceCapture('en', 'browser')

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
        setSelectedCode((prev) => (prev && pts.some((p) => p.code === prev) ? prev : pts[0].code))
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

  const loadSelectedDetail = useCallback(async (code: string) => {
    if (!code) return
    setLoadingDetail(true)
    setDetailError(null)
    try {
      const detail = await getPatient(code)
      setSelectedDetail(detail)
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : 'Unable to load patient details')
    } finally {
      setLoadingDetail(false)
    }
  }, [])

  useEffect(() => {
    void refreshDashboard()
  }, [refreshDashboard])

  useEffect(() => {
    if (doctorView === 'detail' && selectedCode) {
      void loadSelectedDetail(selectedCode)
    }
  }, [doctorView, selectedCode, loadSelectedDetail])

  const openPatientCase = (code: string) => {
    setSelectedCode(code)
    setDoctorView('detail')
    setMobileNav(false)
  }

  const handleUpdateEscalation = async (escalationId: string, action: 'acknowledge' | 'resolve') => {
    await updateEscalation(escalationId, action)
    await refreshDashboard()
    if (doctorView === 'detail' && selectedCode) {
      await loadSelectedDetail(selectedCode)
    }
  }

  const handleDoctorVoiceCommand = async () => {
    if (!doctorVoice.isListening) {
      await doctorVoice.start()
      setVoiceNotice('Listening: say "Enrol patient", "Show alerts", or a patient name / ID…')
      return
    }
    const res = await doctorVoice.stop()
    const spoken = (res.text || doctorVoice.liveText).toLowerCase()
    if (spoken.includes('new') || spoken.includes('consult') || spoken.includes('enrol')) {
      setDoctorView('consult')
      setVoiceNotice('Voice command: Opened Enrol Patient.')
    } else if (spoken.includes('alert') || spoken.includes('escalat')) {
      setDoctorView('alerts')
      setVoiceNotice('Voice command: Opened Live Escalations.')
    } else {
      const matched = patients.find(
        (p) => spoken.includes(p.code.toLowerCase()) || spoken.includes(p.name.split(' ')[0].toLowerCase()),
      )
      if (matched) {
        openPatientCase(matched.code)
        setVoiceNotice(`Voice command: Opened ${matched.name} (${matched.code}).`)
      } else {
        setVoiceNotice(
          spoken
            ? `Heard "${spoken}". Try "Show alerts", "Enrol patient", or a patient name.`
            : 'No speech detected. Try "Show alerts" or "Enrol patient".',
        )
      }
    }
  }

  const openEscalationsCount = escalations.filter((e) => e.status === 'open').length

  return (
    <div className="app-shell">
      <header className="prototype-bar">
        <div className="prototype-brand">
          <span className="brand-mark">
            <HeartPulse size={17} />
          </span>
          <strong>{capabilities?.hospital_name ?? 'Consult-it'}</strong>
          <span className="prototype-label">CONNECTED POC</span>
        </div>

        <div className="mode-switch" role="tablist" aria-label="Application mode">
          <button className={mode === 'doctor' ? 'selected' : ''} onClick={() => setMode('doctor')}>
            <Stethoscope size={15} /> Doctor Dashboard <span className="desktop-label">(Desktop)</span>
          </button>
          <button className={mode === 'patient' ? 'selected' : ''} onClick={() => setMode('patient')}>
            <UserRound size={15} /> Patient App <span className="desktop-label">(Mobile-First)</span>
          </button>
          <button className={mode === 'call' ? 'selected' : ''} onClick={() => setMode('call')}>
            <Phone size={15} /> Voice Call <span className="desktop-label">(Helpline)</span>
          </button>
        </div>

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
                <button
                  key={p.code}
                  onClick={() => {
                    setLoginCode(p.code)
                    setSelectedCode(p.code)
                  }}
                >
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
              <strong>GNANI_API_KEY not set:</strong> using Browser Speech / text mode (set <code>GNANI_API_KEY</code> in{' '}
              <code>.env</code> to enable Gnani STT &amp; TTS).
            </div>
          )}
        </div>
      )}

      {mode === 'doctor' && (
        <div className="doctor-layout">
          <aside className={`sidebar ${mobileNav ? 'nav-open' : ''}`}>
            <div className="sidebar-brand">
              <span className="brand-mark">
                <HeartPulse size={18} />
              </span>
              <div>
                <b>Consult-it Clinic</b>
                <small>{capabilities?.hospital_name ?? 'CARE WORKSPACE'}</small>
              </div>
              <button className="icon-btn mobile-menu-close" onClick={() => setMobileNav(false)} aria-label="Close menu">
                <X size={17} />
              </button>
            </div>

            <div className="side-label">WORKSPACE</div>
            <nav className="side-nav">
              <button
                className={doctorView === 'patients' ? 'active' : ''}
                onClick={() => {
                  setDoctorView('patients')
                  setMobileNav(false)
                }}
              >
                <Users size={17} />
                Patients <span className="nav-count">{patients.length}</span>
              </button>
              <button
                className={doctorView === 'consult' ? 'active' : ''}
                onClick={() => {
                  setDoctorView('consult')
                  setMobileNav(false)
                }}
              >
                <Plus size={17} />
                Enrol patient
              </button>
              <button
                className={doctorView === 'alerts' ? 'active' : ''}
                onClick={() => {
                  setDoctorView('alerts')
                  setMobileNav(false)
                }}
              >
                <Bell size={17} />
                Live escalations
                {openEscalationsCount > 0 && <span className="live-count">{openEscalationsCount}</span>}
              </button>
            </nav>

            <div className="sidebar-spacer" />

            <div className="doctor-profile">
              <div className="avatar">CT</div>
              <div>
                <b>Care Team</b>
                <small>{capabilities?.llm_provider?.toUpperCase() ?? 'FASTAPI'}</small>
              </div>
            </div>
            <div className="sidebar-foot">
              <span className="online-dot" /> {backendError ? 'Backend offline' : 'Connected to FastAPI'}
            </div>
          </aside>

          <main className="doctor-main">
            <div className="doctor-topbar">
              <button
                className="icon-btn mobile-menu-open"
                onClick={() => setMobileNav(!mobileNav)}
                aria-label="Open menu"
              >
                <ListChecks size={20} />
              </button>
              <div className="breadcrumb">
                <span>Care workspace</span>
                <ChevronRight size={14} />
                <b>
                  {doctorView === 'patients'
                    ? 'Patients'
                    : doctorView === 'consult'
                      ? 'Enrol patient'
                      : doctorView === 'alerts'
                        ? 'Live escalations'
                        : selectedCode || 'Patient detail'}
                </b>
              </div>
              <div className="topbar-actions">
                <label className="searchbox">
                  <Search size={16} />
                  <input
                    aria-label="Search patients"
                    placeholder="Search patients or PT code..."
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                </label>
                <button
                  className={`button button-quiet voice-command ${doctorVoice.isListening ? 'text-red-600' : ''}`}
                  onClick={() => void handleDoctorVoiceCommand()}
                >
                  <Mic size={16} /> {doctorVoice.isListening ? 'Listening…' : 'Voice command'}
                </button>
                <button className="button button-primary top-new" onClick={() => setDoctorView('consult')}>
                  <Plus size={16} /> Enrol patient
                </button>
              </div>
            </div>

            {doctorView === 'patients' && (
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
                onOpenCase={openPatientCase}
                onNewConsultation={() => setDoctorView('consult')}
              />
            )}

            {doctorView === 'consult' && (
              <NewConsultationView
                onBack={() => setDoctorView('patients')}
                onEnrolled={async (code) => {
                  await refreshDashboard()
                  setSelectedCode(code)
                  setLoginCode(code)
                }}
                onOpenPatient={openPatientCase}
              />
            )}

            {doctorView === 'detail' && (
              <CaseDetailView
                patient={selectedDetail}
                loading={loadingDetail}
                error={detailError}
                onBack={() => setDoctorView('patients')}
                onRefresh={() => void loadSelectedDetail(selectedCode)}
                onUpdateEscalation={handleUpdateEscalation}
              />
            )}

            {doctorView === 'alerts' && (
              <LiveAlertsView
                escalations={escalations}
                onOpenCase={openPatientCase}
                onUpdateEscalation={handleUpdateEscalation}
              />
            )}
          </main>
        </div>
      )}

      {mode === 'patient' && (
        <PatientAppView
          patients={patients}
          capabilities={capabilities}
          speechMode={speechMode}
          loginCode={loginCode}
          setLoginCode={setLoginCode}
          onSwitchToCallMode={() => setMode('call')}
          onCallEnded={() => void refreshDashboard()}
        />
      )}

      {mode === 'call' && (
        <VoiceCallView
          patients={patients}
          capabilities={capabilities}
          speechMode={speechMode}
          onSpeechModeChange={setSpeechMode}
          initialPatientCode={loginCode}
          onCallEnded={() => void refreshDashboard()}
        />
      )}
    </div>
  )
}
