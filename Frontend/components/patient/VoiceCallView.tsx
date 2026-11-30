'use client'

import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ChevronDown,
  HeartPulse,
  Mic,
  Phone,
  PhoneOff,
  RotateCcw,
  Send,
  ShieldCheck,
  Volume2,
} from 'lucide-react'
import { useVoiceCapture } from '@/hooks/useVoiceCapture'
import {
  endVoiceCall,
  getCallContext,
  sendVoiceAudio,
  sendVoiceTurn,
  startVoiceCall,
} from '@/lib/api/consult-it'
import { speakReply, stopSpeaking } from '@/lib/audio/speechSynthesis'
import { PATIENT_COPY } from '@/lib/i18n/translations'
import type {
  AgentReply,
  CallContextSnapshot,
  Capabilities,
  PatientSummary,
  SpeechMode,
  TranscriptEntry,
} from '@/types/care'

interface VoiceCallViewProps {
  patients: PatientSummary[]
  capabilities: Capabilities | null
  speechMode: SpeechMode
  onSpeechModeChange: (mode: SpeechMode) => void
  initialPatientCode: string
  onCallEnded: () => void
}

interface EndedInfo {
  who: string
  duration: string
  byAgent: boolean
  summary: string | null
  summaryPending: boolean
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

const SPEECH_LABEL: Record<SpeechMode, string> = {
  gnani: 'Gnani voice',
  browser: 'Browser voice',
  off: 'Text only',
}

function systemTone(text: string): 'alert' | 'summary' | 'info' {
  if (text.startsWith('Alert raised') || text.startsWith('Transfer requested')) return 'alert'
  if (text.startsWith('Summary:')) return 'summary'
  return 'info'
}

/** Summaries come back as "- point" lines; show those as a list, anything else as text. */
function SummaryText({ text }: { text: string }) {
  const lines = text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
  const bullets = lines.length > 1 && lines.every((l) => /^[-•*]\s/.test(l))
  if (!bullets) return <p className="vc-ended-summary">{text}</p>
  return (
    <ul className="vc-ended-summary">
      {lines.map((l, i) => (
        <li key={i}>{l.replace(/^[-•*]\s+/, '')}</li>
      ))}
    </ul>
  )
}

function Thread({
  entries,
  thinking = false,
  onReplay,
}: {
  entries: TranscriptEntry[]
  thinking?: boolean
  onReplay?: (text: string) => void
}) {
  return (
    <>
      {entries.map((m, idx) => {
        if (m.role === 'system') {
          const tone = systemTone(m.text)
          return (
            <div key={idx} className={`vc-system vc-system-${tone}`}>
              {tone === 'alert' && <AlertTriangle size={14} />}
              <span>{m.text}</span>
            </div>
          )
        }
        const mine = m.role === 'patient'
        return (
          <div key={idx} className={`vc-msg ${mine ? 'vc-msg-patient' : 'vc-msg-agent'}`}>
            <div className="vc-msg-head">
              <span>{mine ? 'Caller' : 'Helpline'}</span>
              {m.meta && mine && <span className="vc-msg-meta">{m.meta}</span>}
              <time>{m.timestamp}</time>
            </div>
            <div className="vc-bubble">
              <p>{m.text}</p>
              {!mine && onReplay && (
                <button type="button" className="vc-replay" onClick={() => onReplay(m.text)} aria-label="Play this reply">
                  <Volume2 size={14} />
                </button>
              )}
            </div>
          </div>
        )
      })}
      {thinking && (
        <div className="vc-msg vc-msg-agent">
          <div className="vc-msg-head">
            <span>Helpline</span>
          </div>
          <div className="vc-bubble vc-typing" aria-label="The helpline is thinking">
            <i />
            <i />
            <i />
          </div>
        </div>
      )}
    </>
  )
}

export function VoiceCallView({
  patients,
  capabilities,
  speechMode,
  onSpeechModeChange,
  initialPatientCode,
  onCallEnded,
}: VoiceCallViewProps) {
  const [selectedCode, setSelectedCode] = useState(initialPatientCode)
  const [callerNumber, setCallerNumber] = useState('')
  const [direction, setDirection] = useState<'inbound' | 'outbound'>('inbound')
  const [languageOverride, setLanguageOverride] = useState<'' | 'en' | 'hi'>('')

  const [callId, setCallId] = useState<string | null>(null)
  const [callLang, setCallLang] = useState<string>('en')
  const [patientCode, setPatientCode] = useState<string | null>(null)
  const [callSeconds, setCallSeconds] = useState(0)
  const [busy, setBusy] = useState(false)
  const [callError, setCallError] = useState<string | null>(null)
  const [caption, setCaption] = useState('')
  const [typedText, setTypedText] = useState('')
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([])
  const [contextSnapshot, setContextSnapshot] = useState<CallContextSnapshot | null>(null)
  const [isSpeaking, setIsSpeaking] = useState(false)
  const [ended, setEnded] = useState<EndedInfo | null>(null)

  const threadRef = useRef<HTMLDivElement>(null)

  const effectiveLang = callLang.startsWith('hi') ? 'hi' : 'en'
  const t = PATIENT_COPY[effectiveLang]
  const voice = useVoiceCapture(languageOverride || callLang, speechMode)
  const patient = patients.find((p) => p.code === patientCode) ?? null
  const callerName = patient?.name ?? patientCode ?? 'Unidentified caller'

  useEffect(() => {
    setSelectedCode(initialPatientCode)
  }, [initialPatientCode])

  useEffect(() => {
    if (!callId) return
    const timer = window.setInterval(() => setCallSeconds((s) => s + 1), 1000)
    return () => window.clearInterval(timer)
  }, [callId])

  useEffect(() => {
    return () => stopSpeaking()
  }, [])

  // Keep the newest message in view.
  useEffect(() => {
    const el = threadRef.current
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [transcript.length, busy])

  const formatTimer = () =>
    `${String(Math.floor(callSeconds / 60)).padStart(2, '0')}:${String(callSeconds % 60).padStart(2, '0')}`

  const replay = (text: string) =>
    void speakReply(text, callLang, {
      speechMode,
      onStart: () => setIsSpeaking(true),
      onEnd: () => setIsSpeaking(false),
    })

  const refreshContext = async (activeCallId: string) => {
    try {
      const snap = await getCallContext(activeCallId)
      setContextSnapshot(snap)
    } catch {
      // Ignore context fetch errors if call already ended
    }
  }

  const handleAgentResponse = async (res: AgentReply, audioB64?: string | null) => {
    setCallLang(res.language)
    setPatientCode(res.patient_code)
    setCaption(res.reply)

    const ts = formatTimer()
    const entries: TranscriptEntry[] = [
      {
        role: 'agent',
        text: res.reply,
        timestamp: ts,
        meta: res.patient_code ? `Patient ${res.patient_code}` : undefined,
      },
    ]
    for (const esc of res.escalations ?? []) {
      entries.push({
        role: 'system',
        text: `Alert raised: ${String(esc.tier ?? 'urgent')} · ${String(esc.name ?? esc.rule_id ?? '')}`,
        timestamp: ts,
      })
    }
    if (res.transfer_to) {
      entries.push({
        role: 'system',
        text: `Transfer requested to ${res.transfer_to}`,
        timestamp: ts,
      })
    }
    setTranscript((prev) => [...prev, ...entries])

    void refreshContext(res.call_id)

    await speakReply(res.reply, res.language, {
      speechMode,
      audioB64,
      onStart: () => setIsSpeaking(true),
      onEnd: () => setIsSpeaking(false),
    })

    if (res.end_call) {
      setTranscript((prev) => [
        ...prev,
        { role: 'system', text: 'Call ended by safety / agent rule.', timestamp: ts },
      ])
      const who = patients.find((p) => p.code === res.patient_code)?.name ?? res.patient_code ?? 'Unidentified caller'
      setEnded({ who, duration: ts, byAgent: true, summary: null, summaryPending: false })
      setCallId(null)
      onCallEnded()
    }
  }

  const handleStartCall = async () => {
    setCallError(null)
    setBusy(true)
    setTranscript([])
    setContextSnapshot(null)
    setCallSeconds(0)
    setCaption('')
    setPatientCode(null)
    setEnded(null)

    try {
      const code = selectedCode.trim() || null
      const phone = code ? null : callerNumber.trim() || '+91 00000 00999'
      const res = await startVoiceCall({
        direction,
        patient_code: code,
        caller_number: phone,
        provider: speechMode === 'gnani' ? 'gnani' : 'web',
        language: languageOverride || null,
      })
      setCallId(res.call_id)
      await handleAgentResponse(res)
    } catch (err) {
      setCallError(err instanceof Error ? err.message : 'Unable to start helpline call')
    } finally {
      setBusy(false)
    }
  }

  const submitTextTurn = async (text: string, confidence: number | null = null) => {
    if (!callId || !text.trim()) return
    const cleaned = text.trim()
    setTranscript((prev) => [...prev, { role: 'patient', text: cleaned, timestamp: formatTimer() }])
    setBusy(true)
    setCallError(null)
    try {
      const res = await sendVoiceTurn(callId, {
        text: cleaned,
        language: languageOverride || null,
        stt_confidence: confidence,
      })
      await handleAgentResponse(res)
    } catch (err) {
      setCallError(err instanceof Error ? err.message : 'Failed to process voice turn')
    } finally {
      setBusy(false)
    }
  }

  const handleSpeakTurn = async () => {
    if (!callId || busy) return
    stopSpeaking()

    if (!voice.isListening) {
      await voice.start()
      return
    }

    const res = await voice.stop()
    if (res.source === 'gnani') {
      if (!res.wavBlob || res.durationMs < 500) {
        setCallError('Recording was too short. Tap the mic, speak clearly, then tap again.')
        return
      }
      if (res.peak < 0.008) {
        setCallError('No audio detected from your microphone. Check your input device or type below.')
        return
      }
      setBusy(true)
      setCallError(null)
      try {
        const audioReply = await sendVoiceAudio(callId, res.wavBlob, languageOverride || null)
        setTranscript((prev) => [
          ...prev,
          {
            role: 'patient',
            text: audioReply.transcript || '(unclear speech)',
            timestamp: formatTimer(),
            meta: 'Voice',
          },
        ])
        await handleAgentResponse(audioReply, audioReply.audio_b64)
      } catch (err) {
        setCallError(err instanceof Error ? err.message : 'Gnani audio turn failed')
      } finally {
        setBusy(false)
      }
      return
    }

    const spoken = (res.text || voice.liveText).trim()
    if (spoken) {
      await submitTextTurn(spoken, res.confidence)
    }
  }

  const handleEndCall = async () => {
    stopSpeaking()
    if (!callId) return
    const activeId = callId
    setEnded({ who: callerName, duration: formatTimer(), byAgent: false, summary: null, summaryPending: true })
    setCallError(null)
    setCallId(null)
    try {
      const done = await endVoiceCall(activeId, 'completed')
      setEnded((prev) => (prev ? { ...prev, summary: done.summary ?? null, summaryPending: false } : prev))
    } catch {
      // Call may already be ended
      setEnded((prev) => (prev ? { ...prev, summaryPending: false } : prev))
    }
    onCallEnded()
  }

  const errorText = callError || voice.error

  if (!callId) {
    return (
      <main className="call-stage">
        <div className="vc-dialer">
          {ended && (
            <section className="vc-ended" aria-live="polite">
              <div className="vc-ended-head">
                <span className="vc-ended-icon">
                  <PhoneOff size={16} />
                </span>
                <div>
                  <strong>Call with {ended.who} ended</strong>
                  <small>
                    Duration {ended.duration}
                    {ended.byAgent ? ' · ended by the helpline (safety rule)' : ''}
                  </small>
                </div>
              </div>
              {ended.summaryPending ? (
                <p className="vc-ended-summary vc-muted">Writing the call summary for the care team…</p>
              ) : ended.summary ? (
                <SummaryText text={ended.summary} />
              ) : null}
              {transcript.length > 0 && (
                <details className="vc-ended-transcript">
                  <summary>
                    <ChevronDown size={14} /> Transcript ({plural(transcript.filter((m) => m.role !== 'system').length, 'message')})
                  </summary>
                  <div className="vc-thread vc-thread-light">
                    <Thread entries={transcript} />
                  </div>
                </details>
              )}
            </section>
          )}

          <div className="dialer-card">
            <div className="dialer-brand">
              <span className="brand-mark">
                <HeartPulse size={19} />
              </span>
              <div>
                <strong>{capabilities?.hospital_name ?? 'Consult-it Helpline'}</strong>
                <small>{t.callTitle}</small>
              </div>
            </div>

            <div className="dialer-title">
              <h1>{ended ? 'Start another call' : t.enterCaseCall}</h1>
              <p>{t.callSub}</p>
            </div>

            <div className="vc-form">
              <label className="field-label">
                Who is calling?
                <select value={selectedCode} onChange={(e) => setSelectedCode(e.target.value)}>
                  <option value="">Unknown caller (agent asks for Patient ID)</option>
                  {patients.map((p) => (
                    <option key={p.code} value={p.code}>
                      {p.name} · {p.code} {p.conditions.length > 0 ? `· ${p.conditions.join(', ')}` : ''}
                    </option>
                  ))}
                </select>
              </label>

              {!selectedCode && (
                <label className="field-label">
                  Caller phone number <span className="optional">optional</span>
                  <input
                    value={callerNumber}
                    onChange={(e) => setCallerNumber(e.target.value)}
                    placeholder="+91 00000 10002"
                  />
                </label>
              )}

              <div className="field-grid">
                <label className="field-label">
                  Call type
                  <select value={direction} onChange={(e) => setDirection(e.target.value as 'inbound' | 'outbound')}>
                    <option value="inbound">Patient calls in</option>
                    <option value="outbound" disabled={!selectedCode}>
                      Check-in call to patient
                    </option>
                  </select>
                </label>
                <label className="field-label">
                  Language
                  <select value={languageOverride} onChange={(e) => setLanguageOverride(e.target.value as '' | 'en' | 'hi')}>
                    <option value="">Patient&apos;s language</option>
                    <option value="en">English</option>
                    <option value="hi">Hindi</option>
                  </select>
                </label>
              </div>

              <label className="field-label">
                Voice
                <select value={speechMode} onChange={(e) => onSpeechModeChange(e.target.value as SpeechMode)}>
                  {capabilities?.speech_ready && <option value="gnani">Gnani voice (speech in and out)</option>}
                  <option value="browser">Browser voice (Chrome)</option>
                  <option value="off">Text only, no audio</option>
                </select>
              </label>
            </div>

            {errorText && <div className="inline-error-box">{errorText}</div>}

            <button
              type="button"
              className="call-button"
              data-start-call
              onClick={() => void handleStartCall()}
              disabled={busy}
            >
              <Phone size={20} /> {busy ? 'Connecting…' : t.callButton}
            </button>

            <p className="dialer-foot">
              <ShieldCheck size={14} /> Calls are transcribed and shared with the care team.
            </p>
          </div>
        </div>
      </main>
    )
  }

  const status = voice.isListening
    ? { key: 'listening', label: 'Listening', text: voice.liveText || t.listeningCaption }
    : busy
      ? { key: 'thinking', label: 'Thinking', text: 'The helpline is preparing a reply…' }
      : isSpeaking
        ? { key: 'speaking', label: 'Speaking', text: 'The helpline is talking. Tap the mic to interrupt.' }
        : {
            key: 'idle',
            label: 'Your turn',
            text: speechMode === 'off' ? 'Type what the caller says below.' : 'Tap the mic and speak, or type below.',
          }

  return (
    <main className="call-stage active-call" data-call-active>
      <div className="vc-call">
        <section className="vc-panel" aria-label="Call controls">
          <header className="vc-topbar">
            <span className="vc-connected">
              <span className="live-dot" /> Connected · {capabilities?.hospital_name ?? 'Consult-it helpline'}
            </span>
            <span className="vc-timer">{formatTimer()}</span>
          </header>

          <div className="vc-person">
            <div className={`vc-orb ${isSpeaking || voice.isListening ? 'vc-orb-active' : ''}`}>
              <span />
              <span />
              <HeartPulse size={30} />
            </div>
            <h1>{callerName}</h1>
            <p className="vc-person-sub">
              {patient
                ? [patient.code, patient.conditions[0]].filter(Boolean).join(' · ')
                : 'The helpline will ask for the Patient ID'}
            </p>
            <div className="vc-chips">
              <span>{direction === 'inbound' ? 'Patient calling in' : 'Check-in call'}</span>
              <span>{effectiveLang === 'hi' ? 'हिन्दी' : 'English'}</span>
              <span>{SPEECH_LABEL[speechMode]}</span>
            </div>
          </div>

          <div className={`vc-status vc-status-${status.key}`} aria-live="polite">
            <span className="vc-status-label">
              <i /> {status.label}
            </span>
            <p>{status.text}</p>
          </div>

          {errorText && <div className="vc-error">{errorText}</div>}

          {speechMode !== 'off' && (
            <div className="vc-mic-wrap">
              <button
                type="button"
                className={`vc-mic ${voice.isListening ? 'vc-mic-on' : ''}`}
                disabled={busy}
                onClick={() => void handleSpeakTurn()}
                aria-label={voice.isListening ? 'Stop and send' : t.tapToSpeak}
              >
                <Mic size={30} />
              </button>
              <span>{voice.isListening ? 'Tap to send' : busy ? 'Please wait…' : t.tapToSpeak}</span>
            </div>
          )}

          <form
            className="vc-compose"
            onSubmit={(e) => {
              e.preventDefault()
              if (!typedText.trim() || busy) return
              const msg = typedText
              setTypedText('')
              void submitTextTurn(msg)
            }}
          >
            <input
              value={typedText}
              onChange={(e) => setTypedText(e.target.value)}
              placeholder={speechMode === 'off' ? 'Type what the caller says…' : 'Or type a message…'}
              disabled={busy}
              aria-label="Message"
            />
            <button type="submit" aria-label="Send message" disabled={busy || !typedText.trim()}>
              <Send size={16} />
            </button>
          </form>

          <div className="vc-actions">
            {speechMode !== 'off' && (
              <button type="button" className="vc-secondary" onClick={() => replay(caption)} disabled={!caption}>
                <RotateCcw size={15} /> Replay
              </button>
            )}
            <button type="button" className="vc-end" onClick={() => void handleEndCall()}>
              <PhoneOff size={17} /> {t.endCall}
            </button>
          </div>

          <p className="vc-safety">
            <ShieldCheck size={14} /> In an emergency, call {capabilities?.emergency_number ?? '108'}
          </p>
        </section>

        <section className="vc-conversation" aria-label="Conversation">
          <header>
            <strong>Conversation</strong>
            <small>{plural(transcript.filter((m) => m.role !== 'system').length, 'message')}</small>
          </header>
          <div className="vc-thread" ref={threadRef}>
            <Thread entries={transcript} thinking={busy} onReplay={speechMode !== 'off' ? replay : undefined} />
          </div>
          {contextSnapshot && (
            <details className="vc-debug">
              <summary>
                <ChevronDown size={14} /> Agent context (debug)
              </summary>
              <pre>
                {JSON.stringify(
                  {
                    identified: contextSnapshot.identified,
                    language: contextSnapshot.language,
                    spoken_rules: contextSnapshot.spoken_rules,
                    episodes: contextSnapshot.episodes,
                  },
                  null,
                  2,
                )}
              </pre>
            </details>
          )}
        </section>
      </div>
    </main>
  )
}
