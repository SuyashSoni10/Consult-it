'use client'

import { useState } from 'react'
import {
  Bell,
  ChevronRight,
  HeartPulse,
  ListChecks,
  Mic,
  MoreHorizontal,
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
import { SEEDED_ESCALATIONS, SEEDED_PATIENTS } from '@/lib/data/seed'
import type {
  AppMode,
  ConversationSummary,
  DoctorView,
  EscalationItem,
  PatientCase,
} from '@/types/care'

export default function VoiceCareApp() {
  const [mode, setMode] = useState<AppMode>('doctor')
  const [doctorView, setDoctorView] = useState<DoctorView>('patients')
  const [patients, setPatients] = useState<PatientCase[]>(SEEDED_PATIENTS)
  const [escalations, setEscalations] = useState<EscalationItem[]>(SEEDED_ESCALATIONS)
  const [selectedId, setSelectedId] = useState('ravi')
  const [filter, setFilter] = useState('All')
  const [query, setQuery] = useState('')
  const [voiceNotice, setVoiceNotice] = useState('')
  const [mobileNav, setMobileNav] = useState(false)
  const [loginCase, setLoginCase] = useState('1001')
  const [loginPin, setLoginPin] = useState('1234')

  const doctorVoice = useVoiceCapture('en')
  const selectedPatient = patients.find((p) => p.id === selectedId) ?? patients[0]
  const unreadAlertsCount = patients.reduce(
    (sum, p) => sum + p.alerts.filter((a) => !a.acknowledged).length,
    0,
  )

  const updatePatient = (id: string, updater: (p: PatientCase) => PatientCase) => {
    setPatients((prev) => prev.map((p) => (p.id === id ? updater(p) : p)))
  }

  const handleDoctorVoiceCommand = async () => {
    if (doctorVoice.isListening) {
      const res = await doctorVoice.stop()
      const spoken = (res.text || doctorVoice.liveText).toLowerCase()
      if (spoken.includes('new') || spoken.includes('consult')) {
        setDoctorView('consult')
        setVoiceNotice('Voice command: Opened New Consultation.')
      } else if (spoken.includes('red') || spoken.includes('alert')) {
        setFilter('Red flag')
        setDoctorView('patients')
        setVoiceNotice('Voice command: Filtered by Red flag cases.')
      } else if (spoken.includes('ravi')) {
        setSelectedId('ravi')
        setDoctorView('detail')
        setVoiceNotice("Voice command: Opened Ravi Sharma's case.")
      } else if (spoken.includes('sunita')) {
        setSelectedId('sunita')
        setDoctorView('detail')
        setVoiceNotice("Voice command: Opened Sunita Patel's case.")
      } else if (spoken.includes('aman')) {
        setSelectedId('aman')
        setDoctorView('detail')
        setVoiceNotice("Voice command: Opened Aman Kumar's case.")
      } else {
        setVoiceNotice(
          spoken
            ? `Heard "${spoken}". Try "Open Ravi's case", "New consultation", or "Show red flags".`
            : 'Voice command ready: say "Open Ravi\'s case", "New consultation", or "Show red flags".',
        )
      }
    } else {
      await doctorVoice.start()
      setVoiceNotice('Listening for command: "Open Ravi\'s case", "New consultation", or "Show red flags"…')
    }
  }

  const handleToggleMedicineSlot = (patientId: string, medIndex: number, slot: string) => {
    updatePatient(patientId, (p) => ({
      ...p,
      medicines: p.medicines.map((med, i) => {
        if (i !== medIndex) return med
        const exists = med.takenSlots.includes(slot)
        return {
          ...med,
          takenSlots: exists ? med.takenSlots.filter((s) => s !== slot) : [...med.takenSlots, slot],
        }
      }),
    }))
  }

  const handleTriggerDangerAlert = (patientId: string, symptomText: string) => {
    updatePatient(patientId, (p) => ({
      ...p,
      status: 'Red flag',
      alerts: [
        {
          id: `alert-${Date.now()}`,
          text: `Danger sign reported: "${symptomText}"`,
          level: 'red',
          time: 'Just now',
          acknowledged: false,
        },
        ...p.alerts,
      ],
    }))
  }

  const handleCreateEscalation = (patientId: string, question: string) => {
    const newEsc: EscalationItem = {
      id: `esc-${Date.now()}`,
      patientId,
      question,
      status: 'open',
      createdAt: 'Just now',
    }
    setEscalations((prev) => [newEsc, ...prev])
    updatePatient(patientId, (p) => ({
      ...p,
      status: p.status === 'Red flag' ? 'Red flag' : 'Needs attention',
      alerts: [
        {
          id: `alert-esc-${Date.now()}`,
          text: `Escalated question: "${question}"`,
          level: 'amber',
          time: 'Just now',
          acknowledged: false,
        },
        ...p.alerts,
      ],
    }))
  }

  const handleAnswerEscalation = (escalationId: string, replyText: string) => {
    setEscalations((prev) =>
      prev.map((esc) =>
        esc.id === escalationId
          ? { ...esc, status: 'answered', doctorReply: replyText, answeredAt: 'Just now' }
          : esc,
      ),
    )
  }

  const handleMarkEscalationsDelivered = (ids: string[]) => {
    setEscalations((prev) =>
      prev.map((esc) => (ids.includes(esc.id) ? { ...esc, status: 'delivered' } : esc)),
    )
  }

  const handleSaveSummary = (patientId: string, summary: ConversationSummary) => {
    updatePatient(patientId, (p) => ({
      ...p,
      summaries: [summary, ...p.summaries],
    }))
  }

  return (
    <div className="app-shell">
      <header className="prototype-bar">
        <div className="prototype-brand">
          <span className="brand-mark">
            <HeartPulse size={17} />
          </span>
          <strong>Voice Care Companion</strong>
          <span className="prototype-label">PROTOTYPE</span>
        </div>

        <div className="mode-switch" role="tablist" aria-label="Application mode">
          <button className={mode === 'doctor' ? 'selected' : ''} onClick={() => setMode('doctor')}>
            <Stethoscope size={15} /> Doctor Dashboard <span className="desktop-label">(Desktop)</span>
          </button>
          <button className={mode === 'patient' ? 'selected' : ''} onClick={() => setMode('patient')}>
            <UserRound size={15} /> Patient App <span className="desktop-label">(Mobile-First)</span>
          </button>
          <button className={mode === 'call' ? 'selected' : ''} onClick={() => setMode('call')}>
            <Phone size={15} /> Voice Call <span className="desktop-label">(Mobile-First)</span>
          </button>
        </div>

        <div className="quick-fill" tabIndex={0}>
          <Sparkles size={14} />
          <span>Demo Quick-Fill</span>
          <div className="quick-pop">
            {patients.map((p) => (
              <button
                key={p.id}
                onClick={() => {
                  setLoginCase(p.caseNo)
                  setLoginPin(p.pin)
                  setSelectedId(p.id)
                }}
              >
                {p.name.split(' ')[0]}: {p.caseNo} / PIN {p.pin}
              </button>
            ))}
          </div>
        </div>
      </header>

      {mode === 'doctor' && (
        <div className="doctor-layout">
          <aside className={`sidebar ${mobileNav ? 'nav-open' : ''}`}>
            <div className="sidebar-brand">
              <span className="brand-mark">
                <HeartPulse size={18} />
              </span>
              <div>
                <b>Care companion</b>
                <small>CLINIC WORKSPACE</small>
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
                New consultation
              </button>
              <button
                className={doctorView === 'alerts' ? 'active' : ''}
                onClick={() => {
                  setDoctorView('alerts')
                  setMobileNav(false)
                }}
              >
                <Bell size={17} />
                Live alerts
                {unreadAlertsCount > 0 && <span className="live-count">{unreadAlertsCount}</span>}
              </button>
            </nav>

            <div className="sidebar-spacer" />

            <div className="doctor-profile">
              <div className="avatar">DM</div>
              <div>
                <b>Dr. Mehta</b>
                <small>General Physician</small>
              </div>
              <button className="icon-btn" aria-label="Profile options">
                <MoreHorizontal size={18} />
              </button>
            </div>
            <div className="sidebar-foot">
              <span className="online-dot" /> Secure clinical workspace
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
                      ? 'New consultation'
                      : doctorView === 'alerts'
                        ? 'Live alerts'
                        : `Case #${selectedPatient.caseNo}`}
                </b>
              </div>
              <div className="topbar-actions">
                <label className="searchbox">
                  <Search size={16} />
                  <input
                    aria-label="Search patients"
                    placeholder="Search patients..."
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                </label>
                <button
                  className={`button button-quiet voice-command ${doctorVoice.isListening ? 'text-red-600' : ''}`}
                  onClick={handleDoctorVoiceCommand}
                >
                  <Mic size={16} /> {doctorVoice.isListening ? 'Listening…' : 'Voice command'}
                </button>
                <button className="button button-primary top-new" onClick={() => setDoctorView('consult')}>
                  <Plus size={16} /> New consultation
                </button>
              </div>
            </div>

            {doctorView === 'patients' && (
              <PatientsListView
                patients={patients}
                escalations={escalations}
                filter={filter}
                setFilter={setFilter}
                query={query}
                voiceNotice={voiceNotice}
                onDismissVoice={() => setVoiceNotice('')}
                onOpenCase={(id) => {
                  setSelectedId(id)
                  setDoctorView('detail')
                }}
                onNewConsultation={() => setDoctorView('consult')}
              />
            )}

            {doctorView === 'consult' && (
              <NewConsultationView
                patients={patients}
                onBack={() => setDoctorView('patients')}
                onApproveCase={(created) => {
                  setPatients((prev) => [created, ...prev])
                  setSelectedId(created.id)
                  setLoginCase(created.caseNo)
                  setLoginPin(created.pin)
                }}
              />
            )}

            {doctorView === 'detail' && (
              <CaseDetailView
                patient={selectedPatient}
                escalations={escalations}
                onBack={() => setDoctorView('patients')}
                onUpdatePatient={updatePatient}
                onAnswerEscalation={handleAnswerEscalation}
              />
            )}

            {doctorView === 'alerts' && (
              <LiveAlertsView
                patients={patients}
                onOpenCase={(id) => {
                  setSelectedId(id)
                  setDoctorView('detail')
                }}
              />
            )}
          </main>
        </div>
      )}

      {mode === 'patient' && (
        <PatientAppView
          patients={patients}
          escalations={escalations}
          loginCase={loginCase}
          setLoginCase={setLoginCase}
          loginPin={loginPin}
          setLoginPin={setLoginPin}
          onSwitchToCallMode={() => setMode('call')}
          onToggleMedicineSlot={handleToggleMedicineSlot}
          onTriggerDangerAlert={handleTriggerDangerAlert}
          onCreateEscalation={handleCreateEscalation}
          onMarkEscalationsDelivered={handleMarkEscalationsDelivered}
          onSaveSummary={handleSaveSummary}
        />
      )}

      {mode === 'call' && (
        <VoiceCallView
          patients={patients}
          escalations={escalations}
          onTriggerDangerAlert={handleTriggerDangerAlert}
          onCreateEscalation={handleCreateEscalation}
          onMarkEscalationsDelivered={handleMarkEscalationsDelivered}
          onSaveSummary={handleSaveSummary}
        />
      )}
    </div>
  )
}
