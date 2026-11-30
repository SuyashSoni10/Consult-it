'use client'

import { useEffect, useState } from 'react'
import {
  Activity,
  AlertCircle,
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
  UserRound,
  Volume2,
  X,
} from 'lucide-react'
import { useVoiceCapture } from '@/hooks/useVoiceCapture'
import {
  endVoiceCall,
  getPatient,
  sendVoiceAudio,
  sendVoiceTurn,
  startVoiceCall,
} from '@/lib/api/consult-it'
import { speakReply, stopSpeaking } from '@/lib/audio/speechSynthesis'
import { PATIENT_COPY } from '@/lib/i18n/translations'
import type {
  AgentReply,
  Capabilities,
  Language,
  PatientDetail,
  PatientSummary,
  SpeechMode,
  TranscriptEntry,
} from '@/types/care'

interface PatientAppViewProps {
  patients: PatientSummary[]
  capabilities: Capabilities | null
  speechMode: SpeechMode
  loginCode: string
  setLoginCode: (value: string) => void
  onSwitchToCallMode: () => void
  onCallEnded: () => void
}

export function PatientAppView({
  patients,
  capabilities,
  speechMode,
  loginCode,
  setLoginCode,
  onSwitchToCallMode,
  onCallEnded,
}: PatientAppViewProps) {
  const [patient, setPatient] = useState<PatientDetail | null>(null)
  const [loginLoading, setLoginLoading] = useState(false)
  const [loginError, setLoginError] = useState<string | null>(null)
  const [caregiverMode, setCaregiverMode] = useState(false)
  const [caregiverName, setCaregiverName] = useState('')
  const [language, setLanguage] = useState<Language>('en')
  const [helpOpen, setHelpOpen] = useState(false)

  const [chatOpen, setChatOpen] = useState(false)
  const [activeCallId, setActiveCallId] = useState<string | null>(null)
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([])
  const [typedQuery, setTypedQuery] = useState('')
  const [turnBusy, setTurnBusy] = useState(false)
  const [chatError, setChatError] = useState<string | null>(null)
  const [speakingActive, setSpeakingActive] = useState(false)

  const voice = useVoiceCapture(language, speechMode)
  const t = PATIENT_COPY[language]

  useEffect(() => {
    return () => stopSpeaking()
  }, [])

  const loadPatientRecord = async (code: string) => {
    const detail = await getPatient(code.trim().toUpperCase())
    setPatient(detail)
    setLanguage(detail.language.startsWith('hi') ? 'hi' : 'en')
    return detail
  }

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!loginCode.trim()) return
    setLoginError(null)
    setLoginLoading(true)
    try {
      await loadPatientRecord(loginCode)
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : 'Patient ID not found.')
    } finally {
      setLoginLoading(false)
    }
  }

  const ensureCallStarted = async (): Promise<string | null> => {
    if (activeCallId) return activeCallId
    if (!patient) return null
    setChatError(null)
    setTurnBusy(true)
    try {
      const res = await startVoiceCall({
        direction: 'inbound',
        patient_code: patient.code,
        provider: speechMode === 'gnani' ? 'gnani' : 'web',
        language,
      })
      setActiveCallId(res.call_id)
      const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      setTranscript([{ role: 'agent', text: res.reply, timestamp: nowTime }])
      void speakReply(res.reply, res.language, {
        speechMode,
        onStart: () => setSpeakingActive(true),
        onEnd: () => setSpeakingActive(false),
      })
      return res.call_id
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Unable to start check-in session')
      return null
    } finally {
      setTurnBusy(false)
    }
  }

  const appendAgentTurn = async (res: AgentReply, audioB64?: string | null) => {
    const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    const items: TranscriptEntry[] = [{ role: 'agent', text: res.reply, timestamp: nowTime }]
    for (const esc of res.escalations ?? []) {
      items.push({
        role: 'system',
        text: `Care team alert raised (${String(esc.tier ?? 'urgent')}): ${String(esc.name ?? esc.rule_id ?? '')}`,
        timestamp: nowTime,
      })
    }
    setTranscript((prev) => [...prev, ...items])
    await speakReply(res.reply, res.language, {
      speechMode,
      audioB64,
      onStart: () => setSpeakingActive(true),
      onEnd: () => setSpeakingActive(false),
    })
    if (res.end_call && patient) {
      setActiveCallId(null)
      await loadPatientRecord(patient.code)
      onCallEnded()
    }
  }

  const processTextUtterance = async (utterance: string, confidence: number | null = null) => {
    if (!patient || !utterance.trim()) return
    setChatOpen(true)
    const callId = await ensureCallStarted()
    if (!callId) return

    const cleaned = utterance.trim()
    const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    setTranscript((prev) => [...prev, { role: 'patient', text: cleaned, timestamp: nowTime }])
    setTurnBusy(true)
    setChatError(null)
    try {
      const res = await sendVoiceTurn(callId, {
        text: cleaned,
        language,
        stt_confidence: confidence,
      })
      await appendAgentTurn(res)
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Failed to send turn to backend')
    } finally {
      setTurnBusy(false)
    }
  }

  const handleToggleMic = async () => {
    stopSpeaking()
    setChatOpen(true)
    const callId = await ensureCallStarted()
    if (!callId) return

    if (!voice.isListening) {
      await voice.start()
      return
    }

    const res = await voice.stop()
    if (res.source === 'gnani') {
      if (!res.wavBlob || res.durationMs < 500 || res.peak < 0.008) {
        setChatError('No clear speech detected. Tap the mic, speak clearly, then tap again.')
        return
      }
      setTurnBusy(true)
      setChatError(null)
      try {
        const audioReply = await sendVoiceAudio(callId, res.wavBlob, language)
        const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        setTranscript((prev) => [
          ...prev,
          { role: 'patient', text: audioReply.transcript || '(unclear speech)', timestamp: nowTime },
        ])
        await appendAgentTurn(audioReply, audioReply.audio_b64)
      } catch (err) {
        setChatError(err instanceof Error ? err.message : 'Gnani speech request failed')
      } finally {
        setTurnBusy(false)
      }
      return
    }

    const spoken = (res.text || voice.liveText).trim()
    if (spoken) {
      await processTextUtterance(spoken, res.confidence)
    }
  }

  const handleFinishSession = async () => {
    if (!patient) return
    stopSpeaking()
    if (activeCallId) {
      try {
        await endVoiceCall(activeCallId, 'completed')
      } catch {
        // Already closed by emergency script
      }
      setActiveCallId(null)
    }
    setChatOpen(false)
    setTranscript([])
    await loadPatientRecord(patient.code)
    onCallEnded()
  }

  const statusText = speakingActive
    ? 'Agent Speaking...'
    : turnBusy
      ? 'Processing...'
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
              <small>{capabilities?.hospital_name ?? t.brandSubtitle}</small>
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
              {t.patientCodeLabel}
              <input
                required
                value={loginCode}
                onChange={(e) => setLoginCode(e.target.value)}
                placeholder="e.g. PT-20481"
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
            <button className="button button-primary login-button" type="submit" disabled={loginLoading}>
              {loginLoading ? 'Loading…' : t.signInBtn} <ChevronRight size={18} />
            </button>
          </form>

          <div className="login-help">
            <ShieldCheck size={15} />
            <span>{t.privacyNote}</span>
          </div>
          <button type="button" className="login-switch" onClick={() => setHelpOpen((prev) => !prev)}>
            {t.helpPrompt}
          </button>
          {helpOpen && patients.length > 0 && (
            <div className="inline-note-box">
              Enrolled patients:{' '}
              {patients.map((p, i) => (
                <button
                  key={p.code}
                  type="button"
                  className="text-action"
                  style={{ display: 'inline', marginRight: 8 }}
                  onClick={() => setLoginCode(p.code)}
                >
                  {p.name} ({p.code}){i < patients.length - 1 ? ',' : ''}
                </button>
              ))}
            </div>
          )}
        </div>
      </main>
    )
  }

  const primaryEpisode = patient.episodes[0]
  const openAlerts = patient.escalations.filter((e) => e.status === 'open')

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
              <span>{caregiverMode && caregiverName ? `${caregiverName} · CAREGIVER` : patient.code}</span>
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
                setPatient(null)
                setActiveCallId(null)
                setChatOpen(false)
              }}
            >
              <LogOut size={16} />
            </button>
          </div>
        </header>

        <div className="patient-scroll">
          {primaryEpisode && (
            <div className="patient-day-card">
              <div>
                <span>{primaryEpisode.condition}</span>
                <strong>
                  {t.dayLabel} {primaryEpisode.day_number}
                </strong>
              </div>
              <span className="badge phase-badge">{primaryEpisode.phases[0] ?? primaryEpisode.anchor}</span>
              <p style={{ fontSize: 12, marginTop: 8, opacity: 0.9 }}>{primaryEpisode.diagnosis}</p>
            </div>
          )}

          {openAlerts.length > 0 && (
            <div className="doctor-reply">
              <div className="reply-top">
                <span className="reply-icon">
                  <AlertCircle size={16} />
                </span>
                <span>{t.doctorAlertsTitle}</span>
              </div>
              {openAlerts.slice(0, 2).map((esc) => (
                <p key={esc.id} style={{ marginTop: 4 }}>
                  {esc.tier.toUpperCase()}: {esc.name}
                </p>
              ))}
            </div>
          )}

          <section className="patient-section medicines-section">
            <div className="patient-section-heading">
              <div>
                <span className="eyebrow">{t.yourPlan}</span>
                <h2>{t.todaysMedicines}</h2>
              </div>
            </div>
            {patient.episodes.flatMap((ep) => ep.prescriptions).length === 0 ? (
              <p className="small-copy">No active prescriptions recorded.</p>
            ) : (
              patient.episodes.flatMap((ep) =>
                ep.prescriptions.map((rx, idx) => (
                  <article className="patient-medicine" key={`${ep.plan_id}-${idx}`}>
                    <div className="patient-med-body">
                      <span className="patient-med-icon">
                        <Activity size={17} />
                      </span>
                      <div>
                        <strong>{rx}</strong>
                        <p>{ep.condition}</p>
                      </div>
                    </div>
                  </article>
                )),
              )
            )}
          </section>

          <section className="patient-section">
            <div className="patient-section-heading">
              <div>
                <span className="eyebrow">HISTORY</span>
                <h2>{t.recentReadings}</h2>
              </div>
            </div>
            {patient.readings.length === 0 ? (
              <p className="small-copy">No readings recorded yet. Start a voice check-in below.</p>
            ) : (
              <div className="patient-tips">
                {patient.readings.slice(0, 5).map((r, idx) => (
                  <div key={`${r.parameter}-${idx}`}>
                    <span>
                      <CheckCircle2 size={16} />
                    </span>
                    <p>
                      <strong>{r.name}:</strong> {r.value}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>

          {patient.calls.length > 0 && (
            <section className="patient-section">
              <div className="patient-section-heading">
                <div>
                  <span className="eyebrow">CALL LOG</span>
                  <h2>{t.recentCalls}</h2>
                </div>
              </div>
              {patient.calls.slice(0, 3).map((call) => (
                <div className="summary-card" key={call.id} style={{ marginBottom: 8 }}>
                  <div className="summary-date">
                    <span>
                      <Clock3 size={12} style={{ display: 'inline', marginRight: 4 }} />
                      {new Date(call.started_at).toLocaleString('en-IN')} · {call.turns} turns
                    </span>
                  </div>
                  {call.summary && <p style={{ fontSize: 13, marginTop: 4 }}>{call.summary}</p>}
                </div>
              ))}
            </section>
          )}
        </div>

        <div className="patient-dock">
          <div className="pipeline-state">
            <span className={voice.isListening ? 'pipeline-live' : ''} />
            {statusText}
            <em className="source-pill">{speechMode.toUpperCase()}</em>
          </div>
          <button
            type="button"
            className="talk-button"
            onClick={() => {
              setChatOpen(true)
              void ensureCallStarted()
            }}
          >
            <span className="mic-pulse">
              <Mic size={23} />
            </span>
            <span>
              <strong>{t.holdToTalk}</strong>
              <small>{t.voiceSubtitle}</small>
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
              <span className={turnBusy ? 'current' : ''}>Rule Engine</span>
              <i />
              <span className={speakingActive ? 'current' : ''}>Speaking</span>
            </div>

            {(chatError || voice.error) && <div className="inline-error-box">{chatError || voice.error}</div>}

            <div className="chat-messages">
              {transcript.map((m, i) => (
                <div key={i} className={`chat-bubble ${m.role === 'system' ? 'agent' : m.role}`}>
                  <span>{m.text}</span>
                  {m.role === 'agent' && (
                    <button
                      type="button"
                      aria-label="Replay message"
                      onClick={() =>
                        void speakReply(m.text, language, {
                          speechMode,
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
              <button type="button" disabled={turnBusy} onClick={() => void processTextUtterance(t.quickWhy)}>
                {t.quickWhy}
              </button>
              <button
                type="button"
                className="danger-quick"
                disabled={turnBusy}
                onClick={() => void processTextUtterance(t.quickDanger)}
              >
                {t.quickDanger}
              </button>
              <button type="button" disabled={turnBusy} onClick={() => void processTextUtterance(t.quickFine)}>
                {t.quickFine}
              </button>
              {speechMode !== 'off' && (
                <button type="button" disabled={turnBusy} onClick={() => void handleToggleMic()}>
                  <Mic size={13} /> {voice.isListening ? 'Stop & send' : 'Speak'}
                </button>
              )}
            </div>

            <form
              className="drawer-text-row"
              onSubmit={(e) => {
                e.preventDefault()
                if (!typedQuery.trim() || turnBusy) return
                const msg = typedQuery
                setTypedQuery('')
                void processTextUtterance(msg)
              }}
            >
              <input
                value={typedQuery}
                onChange={(e) => setTypedQuery(e.target.value)}
                placeholder="Type your message…"
                disabled={turnBusy}
              />
              <button type="submit" className="icon-btn" aria-label="Send message" disabled={turnBusy}>
                <Send size={15} />
              </button>
            </form>

            <button type="button" className="button button-primary save-checkin" onClick={() => void handleFinishSession()}>
              <CheckCircle2 size={16} /> {t.endAndSave}
            </button>
          </div>
        )}
      </div>
    </main>
  )
}
