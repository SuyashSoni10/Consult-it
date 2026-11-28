'use client'

import { useEffect, useState } from 'react'
import {
  Activity,
  AlertCircle,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock3,
  HeartPulse,
  LogOut,
  Mic,
  Phone,
  Send,
  ShieldCheck,
  Sparkles,
  UserRound,
  Volume2,
  X,
} from 'lucide-react'
import { useVoiceCapture } from '@/hooks/useVoiceCapture'
import {
  buildGreetingPrompt,
  createInitialAgentState,
  runStructuredPatientTurn,
} from '@/lib/agent/patientAgent'
import { speakText, stopSpeaking } from '@/lib/audio/speechSynthesis'
import { getActivePhase } from '@/lib/data/seed'
import { PATIENT_COPY } from '@/lib/i18n/translations'
import type {
  AgentSessionState,
  ConversationSummary,
  EscalationItem,
  Language,
  PatientCase,
  TranscriptEntry,
} from '@/types/care'

interface PatientAppViewProps {
  patients: PatientCase[]
  escalations: EscalationItem[]
  loginCase: string
  setLoginCase: (value: string) => void
  loginPin: string
  setLoginPin: (value: string) => void
  onSwitchToCallMode: () => void
  onToggleMedicineSlot: (patientId: string, medIndex: number, slot: string) => void
  onTriggerDangerAlert: (patientId: string, symptomText: string) => void
  onCreateEscalation: (patientId: string, question: string) => void
  onMarkEscalationsDelivered: (ids: string[]) => void
  onSaveSummary: (patientId: string, summary: ConversationSummary) => void
}

export function PatientAppView({
  patients,
  escalations,
  loginCase,
  setLoginCase,
  loginPin,
  setLoginPin,
  onSwitchToCallMode,
  onToggleMedicineSlot,
  onTriggerDangerAlert,
  onCreateEscalation,
  onMarkEscalationsDelivered,
  onSaveSummary,
}: PatientAppViewProps) {
  const [loggedInPatientId, setLoggedInPatientId] = useState<string | null>(null)
  const [loginError, setLoginError] = useState<string | null>(null)
  const [caregiverMode, setCaregiverMode] = useState(false)
  const [caregiverName, setCaregiverName] = useState('')
  const [language, setLanguage] = useState<Language>('en')
  const [chatOpen, setChatOpen] = useState(false)
  const [typedQuery, setTypedQuery] = useState('')
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([])
  const [agentState, setAgentState] = useState<AgentSessionState | null>(null)
  const [dismissedReplyIds, setDismissedReplyIds] = useState<Record<string, boolean>>({})
  const [helpOpen, setHelpOpen] = useState(false)
  const [speakingActive, setSpeakingActive] = useState(false)

  const voice = useVoiceCapture(language)
  const t = PATIENT_COPY[language]
  const patient = patients.find((p) => p.id === loggedInPatientId) ?? null

  useEffect(() => {
    return () => stopSpeaking()
  }, [])

  const answeredEscalations = patient
    ? escalations.filter(
        (esc) =>
          esc.patientId === patient.id &&
          (esc.status === 'answered' || esc.status === 'delivered') &&
          esc.doctorReply &&
          !dismissedReplyIds[esc.id],
      )
    : []

  const latestDoctorReply = answeredEscalations[0]

  const handleLogin = (e: React.FormEvent) => {
    e.preventDefault()
    setLoginError(null)
    const match = patients.find(
      (p) => p.approved && p.caseNo === loginCase.trim() && p.pin === loginPin.trim(),
    )
    if (!match) {
      setLoginError('Case not found or not yet approved. Check your case number and 4-digit PIN.')
      return
    }
    setLoggedInPatientId(match.id)
    setLanguage(match.language)
    const initialState = createInitialAgentState(match)
    setAgentState(initialState)
    const greeting = buildGreetingPrompt(match, match.language, latestDoctorReply?.doctorReply)
    setTranscript([
      {
        role: 'agent',
        text: greeting,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      },
    ])
  }

  const processPatientUtterance = (utterance: string) => {
    if (!patient || !utterance.trim()) return
    const currentState = agentState ?? createInitialAgentState(patient)
    const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

    const outcome = runStructuredPatientTurn({
      patient,
      language,
      utterance,
      state: currentState,
      escalations,
    })

    setAgentState(outcome.nextState)
    setTranscript((prev) => [
      ...prev,
      { role: 'patient', text: utterance.trim(), timestamp: nowTime },
      { role: 'agent', text: outcome.reply, timestamp: nowTime },
    ])
    setChatOpen(true)

    if (outcome.dangerTriggered) {
      onTriggerDangerAlert(patient.id, utterance.trim())
    }
    if (outcome.escalationCreated) {
      onCreateEscalation(patient.id, outcome.escalationCreated)
    }
    if (outcome.deliveredEscalationIds.length > 0) {
      onMarkEscalationsDelivered(outcome.deliveredEscalationIds)
    }
    for (const medIndex of outcome.markedMedicineIndices) {
      const med = patient.medicines[medIndex]
      const pendingSlot = med?.timings.find((slot) => !med.takenSlots.includes(slot)) ?? med?.timings[0]
      if (med && pendingSlot && !med.takenSlots.includes(pendingSlot)) {
        onToggleMedicineSlot(patient.id, medIndex, pendingSlot)
      }
    }

    speakText(outcome.reply, language, {
      onStart: () => setSpeakingActive(true),
      onEnd: () => setSpeakingActive(false),
    })
  }

  const handleToggleMic = async () => {
    stopSpeaking()
    setChatOpen(true)
    if (voice.isListening) {
      const res = await voice.stop()
      const spoken = (res.text || voice.liveText).trim()
      if (spoken) {
        processPatientUtterance(spoken)
      }
    } else {
      await voice.start()
    }
  }

  const handleFinishSession = () => {
    if (!patient) return
    stopSpeaking()
    const patientUtterances = transcript.filter((m) => m.role === 'patient').map((m) => m.text)
    const missedDoses = patient.medicines.reduce(
      (sum, med) => sum + Math.max(0, med.timings.length - med.takenSlots.length),
      0,
    )

    onSaveSummary(patient.id, {
      id: `sum-${Date.now()}`,
      date: 'Today · Just now',
      channel: 'app',
      symptoms: patientUtterances[0] ?? 'Routine daily check-in',
      missed: missedDoses > 0 ? `${missedDoses} dose(s) pending` : 'None',
      questions: patientUtterances.join('; ') || 'None',
      alerts: patient.status === 'Red flag' ? 'Red flag triggered' : 'No alerts',
      transcript,
    })

    setChatOpen(false)
    setTranscript([])
    setAgentState(createInitialAgentState(patient))
  }

  const statusText = speakingActive
    ? 'Agent Speaking...'
    : voice.status === 'Idle'
      ? t.readyPrompt
      : voice.status

  if (!patient) {
    return (
      <main className="patient-stage">
        <div className="phone-frame">
          <div className="patient-login-brand">
            <span className="brand-mark">
              <HeartPulse size={20} />
            </span>
            <div>
              <strong>{t.brandTitle}</strong>
              <small>{t.brandSubtitle}</small>
            </div>
            <button
              type="button"
              className="language-button"
              onClick={() => setLanguage((prev) => (prev === 'en' ? 'hi' : 'en'))}
            >
              {language === 'hi' ? 'हिन्दी' : 'EN'} <span>|</span> {language === 'hi' ? 'EN' : 'हिन्दी'}
            </button>
          </div>

          <div className="login-segment">
            <button type="button" className="active">
              <UserRound size={16} /> {t.appTab}
            </button>
            <button type="button" onClick={onSwitchToCallMode}>
              <Phone size={16} /> {t.callTab}
            </button>
          </div>

          <div className="login-welcome">
            <span className="eyebrow">{t.welcomeEyebrow}</span>
            <h1>{t.welcomeTitle}</h1>
            <p>{t.welcomeBody}</p>
          </div>

          <form className="patient-login-form" onSubmit={handleLogin}>
            <label className="field-label">
              {t.caseNumberLabel}
              <input
                inputMode="numeric"
                required
                maxLength={6}
                value={loginCase}
                onChange={(e) => setLoginCase(e.target.value)}
                placeholder="e.g. 1001"
              />
            </label>
            <label className="field-label">
              {t.pinLabel}
              <input
                inputMode="numeric"
                type="password"
                required
                maxLength={4}
                value={loginPin}
                onChange={(e) => setLoginPin(e.target.value)}
                placeholder="••••"
              />
            </label>
            <label className="caregiver-toggle">
              <input
                type="checkbox"
                checked={caregiverMode}
                onChange={(e) => setCaregiverMode(e.target.checked)}
              />
              <span>{t.caregiverToggle}</span>
            </label>
            {caregiverMode && (
              <label className="field-label">
                {t.caregiverNameLabel}
                <input
                  required
                  value={caregiverName}
                  onChange={(e) => setCaregiverName(e.target.value)}
                  placeholder="Caregiver name"
                />
              </label>
            )}
            {loginError && <div className="inline-error-box">{loginError}</div>}
            <button className="button button-primary login-button" type="submit">
              {t.signInBtn} <ChevronRight size={18} />
            </button>
          </form>

          <div className="login-help">
            <ShieldCheck size={15} />
            <span>{t.privacyNote}</span>
          </div>
          <button type="button" className="login-switch" onClick={() => setHelpOpen((prev) => !prev)}>
            {t.helpPrompt}
          </button>
          {helpOpen && (
            <div className="inline-note-box">
              Demo credentials: Ravi (`1001 / 1234`), Sunita (`1002 / 2345`), Aman (`1003 / 3456`).
            </div>
          )}
        </div>
      </main>
    )
  }

  const activePhase = getActivePhase(patient)
  const totalSlots = patient.medicines.reduce((sum, med) => sum + med.timings.length, 0)
  const completedSlots = patient.medicines.reduce((sum, med) => sum + med.takenSlots.length, 0)

  return (
    <main className="patient-stage">
      <div className="phone-frame patient-home-frame">
        <header className="patient-header">
          <div className="patient-header-person">
            <div className="patient-avatar avatar-0">
              {patient.name
                .split(' ')
                .map((x) => x[0])
                .join('')
                .slice(0, 2)}
            </div>
            <div>
              <span>{caregiverMode && caregiverName ? `${caregiverName} · CAREGIVER` : t.companionEyebrow}</span>
              <strong>{patient.name}</strong>
            </div>
          </div>
          <div className="patient-header-actions">
            <button
              type="button"
              className="language-button"
              onClick={() => setLanguage((prev) => (prev === 'en' ? 'hi' : 'en'))}
            >
              {language === 'hi' ? 'हिन्दी' : 'EN'} <span>|</span> {language === 'hi' ? 'EN' : 'हिन्दी'}
            </button>
            <button
              type="button"
              className="icon-btn"
              title={t.signOut}
              aria-label={t.signOut}
              onClick={() => {
                stopSpeaking()
                setLoggedInPatientId(null)
                setChatOpen(false)
              }}
            >
              <LogOut size={16} />
            </button>
          </div>
        </header>

        <div className="patient-scroll">
          <div className="patient-day-card">
            <div>
              <span>{t.careJourney}</span>
              <strong>
                {t.dayLabel} {patient.day} <small>{t.ofLabel} {patient.tenure}</small>
              </strong>
            </div>
            <span className="badge phase-badge">{activePhase.name}</span>
            <div className="patient-progress">
              <i style={{ width: `${Math.min(100, (patient.day / Math.max(1, patient.tenure)) * 100)}%` }} />
            </div>
          </div>

          {latestDoctorReply && latestDoctorReply.doctorReply && (
            <div className="doctor-reply">
              <div className="reply-top">
                <span className="reply-icon">
                  <Volume2 size={16} />
                </span>
                <span>{t.doctorReplyTitle}</span>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label="Dismiss reply"
                  onClick={() =>
                    setDismissedReplyIds((prev) => ({ ...prev, [latestDoctorReply.id]: true }))
                  }
                >
                  <X size={15} />
                </button>
              </div>
              <p>“{latestDoctorReply.doctorReply}”</p>
              <button
                type="button"
                className="reply-listen"
                onClick={() => {
                  onMarkEscalationsDelivered([latestDoctorReply.id])
                  speakText(latestDoctorReply.doctorReply ?? '', language)
                }}
              >
                <Volume2 size={15} /> {t.listenReply}
              </button>
            </div>
          )}

          <section className="patient-section">
            <div className="patient-section-heading">
              <div>
                <span className="eyebrow">{t.madeForYou}</span>
                <h2>{t.dailyTipsTitle}</h2>
              </div>
              <span className="sparkle-dot">
                <Sparkles size={17} />
              </span>
            </div>
            <div className="patient-tips">
              {patient.tips.map((tip, i) => (
                <div key={i}>
                  <span>
                    <CheckCircle2 size={16} />
                  </span>
                  <p>{tip}</p>
                </div>
              ))}
              {patient.dangerSigns.map((sign) => (
                <div className="tip-danger" key={sign.id}>
                  <span>
                    <AlertCircle size={16} />
                  </span>
                  <p>
                    {sign.symptom}: {sign.emergencyInstruction}
                  </p>
                </div>
              ))}
            </div>
          </section>

          <section className="patient-section medicines-section">
            <div className="patient-section-heading">
              <div>
                <span className="eyebrow">{t.yourPlan}</span>
                <h2>{t.todaysMedicines}</h2>
              </div>
              <span className="medicine-count">
                {completedSlots}/{totalSlots} {t.doneLabel}
              </span>
            </div>
            {patient.medicines.map((med, medIndex) =>
              med.timings.map((slot) => {
                const isTaken = med.takenSlots.includes(slot)
                return (
                  <article className="patient-medicine" key={`${med.id}-${slot}`}>
                    <div className="medicine-time">
                      <Clock3 size={15} />
                      {slot}
                    </div>
                    <div className="patient-med-body">
                      <span className="patient-med-icon">
                        <Activity size={17} />
                      </span>
                      <div>
                        <strong>
                          {med.name} · {med.dose}
                        </strong>
                        <p>{med.purpose}</p>
                      </div>
                    </div>
                    <button
                      type="button"
                      className={`taken-button ${isTaken ? 'is-taken' : ''}`}
                      onClick={() => onToggleMedicineSlot(patient.id, medIndex, slot)}
                    >
                      {isTaken ? (
                        <>
                          <Check size={17} /> {t.taken}
                        </>
                      ) : (
                        <>
                          {t.markTaken} <ChevronRight size={17} />
                        </>
                      )}
                    </button>
                  </article>
                )
              }),
            )}
          </section>

          <section className="patient-section next-visit">
            <CalendarDays size={18} />
            <div>
              <span>{t.nextVisit}</span>
              <strong>
                {new Date(`${patient.appointment}T00:00:00`).toLocaleDateString(
                  language === 'hi' ? 'hi-IN' : 'en-IN',
                  { day: 'numeric', month: 'long' },
                )}
              </strong>
            </div>
          </section>
        </div>

        <div className="patient-dock">
          <div className="pipeline-state">
            <span className={voice.isListening ? 'pipeline-live' : ''} />
            {statusText}
            {voice.lastSource && (
              <em className="source-pill">
                {voice.lastSource === 'wispr' ? 'Wispr Flow' : 'Browser Speech'}
              </em>
            )}
          </div>
          <button type="button" className="talk-button" onClick={handleToggleMic}>
            <span className="mic-pulse">
              <Mic size={23} />
            </span>
            <span>
              <strong>{voice.isListening ? 'Listening… Tap to send' : t.holdToTalk}</strong>
              <small>{t.wisprSubtitle}</small>
            </span>
            <ChevronDown className={chatOpen ? 'rotate' : ''} size={18} />
          </button>
        </div>

        {chatOpen && (
          <div className="conversation-drawer">
            <div className="drawer-handle" />
            <div className="drawer-heading">
              <div>
                <span className="eyebrow">{t.voiceCheckin}</span>
                <h3>{t.howCanIHelp}</h3>
              </div>
              <button
                type="button"
                className="icon-btn"
                aria-label="Close conversation"
                onClick={() => setChatOpen(false)}
              >
                <X size={18} />
              </button>
            </div>

            <div className="voice-pipeline">
              <span className={!voice.isListening && !speakingActive ? 'current' : ''}>Idle</span>
              <i />
              <span className={voice.isListening ? 'current' : ''}>Listening</span>
              <i />
              <span className={voice.status.includes('Transcribing') ? 'current' : ''}>Wispr STT</span>
              <i />
              <span className={speakingActive ? 'current' : ''}>Speaking</span>
            </div>

            <div className="chat-messages">
              {transcript.map((m, i) => (
                <div key={i} className={`chat-bubble ${m.role}`}>
                  <span>{m.text}</span>
                  {m.role === 'agent' && (
                    <button
                      type="button"
                      aria-label="Replay message"
                      onClick={() =>
                        speakText(m.text, language, {
                          onStart: () => setSpeakingActive(true),
                          onEnd: () => setSpeakingActive(false),
                        })
                      }
                    >
                      <Volume2 size={16} />
                    </button>
                  )}
                </div>
              ))}
              {transcript.length === 0 && <p className="chat-empty">{t.tryQuestion}</p>}
            </div>

            <div className="quick-questions">
              <button type="button" onClick={() => processPatientUtterance(t.quickWhy)}>
                {t.quickWhy}
              </button>
              <button type="button" className="danger-quick" onClick={() => processPatientUtterance(t.quickDanger)}>
                {t.quickDanger}
              </button>
              <button type="button" onClick={() => processPatientUtterance(t.quickScope)}>
                {t.quickScope}
              </button>
              <button type="button" onClick={handleToggleMic}>
                <Mic size={13} /> {voice.isListening ? 'Stop mic' : 'Speak'}
              </button>
            </div>

            <form
              className="drawer-text-row"
              onSubmit={(e) => {
                e.preventDefault()
                if (!typedQuery.trim()) return
                processPatientUtterance(typedQuery)
                setTypedQuery('')
              }}
            >
              <input
                value={typedQuery}
                onChange={(e) => setTypedQuery(e.target.value)}
                placeholder="Optional: type a message…"
              />
              <button type="submit" className="icon-btn" aria-label="Send message">
                <Send size={15} />
              </button>
            </form>

            <button type="button" className="button button-primary save-checkin" onClick={handleFinishSession}>
              <CheckCircle2 size={16} /> {t.endAndSave}
            </button>
          </div>
        )}
      </div>
    </main>
  )
}
