'use client'

import { useEffect, useState } from 'react'
import { ChevronDown, HeartPulse, Mic, Phone, Send, ShieldCheck, Volume2 } from 'lucide-react'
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
  const [showContext, setShowContext] = useState(false)
  const [isSpeaking, setIsSpeaking] = useState(false)

  const effectiveLang = callLang.startsWith('hi') ? 'hi' : 'en'
  const t = PATIENT_COPY[effectiveLang]
  const voice = useVoiceCapture(languageOverride || callLang, speechMode)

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

  const formatTimer = () =>
    `${String(Math.floor(callSeconds / 60)).padStart(2, '0')}:${String(callSeconds % 60).padStart(2, '0')}`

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
            meta: 'Gnani STT',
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
    setCallId(null)
    try {
      const ended = await endVoiceCall(activeId, 'completed')
      if (ended.summary) {
        setTranscript((prev) => [
          ...prev,
          { role: 'system', text: `Summary: ${ended.summary}`, timestamp: formatTimer() },
        ])
      }
    } catch {
      // Call may already be ended
    }
    onCallEnded()
  }

  return (
    <main className={`call-stage ${callId ? 'active-call' : ''}`}>
      {!callId ? (
        <div className="dialer-card" style={{ maxWidth: 480 }}>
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
            <span className="eyebrow">REAL BACKEND CALL SESSION</span>
            <h1>{t.enterCaseCall}</h1>
            <p>{t.callSub}</p>
          </div>

          <div className="patient-login-form" style={{ textAlign: 'left' }}>
            <label className="field-label">
              Caller / Patient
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
                Caller phone number <span className="optional">Optional caller-ID</span>
                <input
                  value={callerNumber}
                  onChange={(e) => setCallerNumber(e.target.value)}
                  placeholder="+91 00000 10002"
                />
              </label>
            )}

            <div className="field-grid">
              <label className="field-label">
                Direction
                <select value={direction} onChange={(e) => setDirection(e.target.value as 'inbound' | 'outbound')}>
                  <option value="inbound">Inbound (patient calls)</option>
                  <option value="outbound" disabled={!selectedCode}>
                    Outbound (check-in call)
                  </option>
                </select>
              </label>
              <label className="field-label">
                Language
                <select value={languageOverride} onChange={(e) => setLanguageOverride(e.target.value as '' | 'en' | 'hi')}>
                  <option value="">Patient default</option>
                  <option value="en">English (en)</option>
                  <option value="hi">Hindi (hi)</option>
                </select>
              </label>
            </div>

            <label className="field-label">
              Speech engine
              <select value={speechMode} onChange={(e) => onSpeechModeChange(e.target.value as SpeechMode)}>
                {capabilities?.speech_ready && <option value="gnani">Gnani Vachana STT + TTS</option>}
                <option value="browser">Browser Speech (Chrome) + Text</option>
                <option value="off">Text only (silent)</option>
              </select>
            </label>
          </div>

          {(callError || voice.error) && <div className="inline-error-box">{callError || voice.error}</div>}

          <button type="button" className="call-button" onClick={() => void handleStartCall()} disabled={busy}>
            <Phone size={20} /> {busy ? 'Connecting…' : t.callButton}
          </button>

          <p className="dialer-foot">
            <ShieldCheck size={14} /> Connected to POST /voice/calls and LangChain rule engine.
          </p>
        </div>
      ) : (
        <div className="active-call-content">
          <div className="call-top">
            <span className="live-dot" /> CONNECTED <span>·</span>{' '}
            {(capabilities?.hospital_name ?? 'CONSULT-IT HELPLINE').toUpperCase()}
          </div>

          <div className="call-person">
            <div className={`voice-orb ${isSpeaking || voice.isListening ? 'orb-speaking' : ''}`}>
              <span />
              <span />
              <span />
              <HeartPulse size={32} />
            </div>
            <h1>{patientCode ?? 'Unidentified Caller'}</h1>
            <span className="call-timer">{formatTimer()}</span>
            <span className="call-case">
              {direction.toUpperCase()} · {callLang.toUpperCase()} · {speechMode.toUpperCase()}
            </span>
          </div>

          <div className="live-caption">
            <span>{voice.isListening ? 'LISTENING' : busy ? 'THINKING' : 'AGENT REPLY'}</span>
            <p>{voice.isListening ? voice.liveText || t.listeningCaption : caption}</p>
            <button
              type="button"
              onClick={() =>
                void speakReply(caption, callLang, {
                  speechMode,
                  onStart: () => setIsSpeaking(true),
                  onEnd: () => setIsSpeaking(false),
                })
              }
            >
              <Volume2 size={15} /> Replay spoken message
            </button>
          </div>

          {transcript.length > 0 && (
            <div
              className="surface-card"
              style={{ width: '100%', maxHeight: 200, overflowY: 'auto', marginBottom: 14, textAlign: 'left' }}
            >
              {transcript.map((m, idx) => (
                <p key={idx} className="transcript-line" style={{ fontSize: 13, marginBottom: 6 }}>
                  <strong>{m.role.toUpperCase()}:</strong> {m.text}
                </p>
              ))}
            </div>
          )}

          {(callError || voice.error) && <div className="inline-error-box">{callError || voice.error}</div>}

          {speechMode !== 'off' && (
            <button
              type="button"
              className={`speak-zone ${voice.isListening ? 'speaking' : ''}`}
              disabled={busy}
              onClick={() => void handleSpeakTurn()}
            >
              <span>
                <Mic size={29} />
              </span>
              <strong>{voice.isListening ? 'Listening… Tap to send' : busy ? 'Processing…' : t.tapToSpeak}</strong>
              <small>
                {speechMode === 'gnani'
                  ? '16kHz WAV -> Gnani STT + TTS'
                  : 'Chrome Web Speech -> POST /voice/calls/{id}/turns'}
              </small>
            </button>
          )}

          <form
            className="drawer-text-row"
            style={{ width: '100%', marginTop: 10 }}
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
              placeholder="Type what the caller says…"
              disabled={busy}
            />
            <button type="submit" className="icon-btn" aria-label="Send turn" disabled={busy}>
              <Send size={15} />
            </button>
          </form>

          <button type="button" className="end-call" onClick={() => void handleEndCall()}>
            <Phone size={18} /> {t.endCall}
          </button>

          {contextSnapshot && (
            <div style={{ width: '100%', marginTop: 12, textAlign: 'left' }}>
              <button
                type="button"
                className="text-action"
                style={{ color: '#e2e8f0' }}
                onClick={() => setShowContext((prev) => !prev)}
              >
                <ChevronDown size={14} /> {showContext ? 'Hide' : 'Show'} agent context (debug)
              </button>
              {showContext && (
                <pre
                  style={{
                    marginTop: 8,
                    padding: 10,
                    borderRadius: 8,
                    background: 'rgba(15, 23, 42, 0.85)',
                    color: '#cbd5e1',
                    fontSize: 11,
                    maxHeight: 220,
                    overflow: 'auto',
                  }}
                >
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
              )}
            </div>
          )}

          <p className="call-safety">
            <ShieldCheck size={14} /> Emergency number: {capabilities?.emergency_number ?? '108'}
          </p>
        </div>
      )}
    </main>
  )
}
