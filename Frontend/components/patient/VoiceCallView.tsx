'use client'

import { useEffect, useState } from 'react'
import { ArrowLeft, HeartPulse, Mic, Phone, ShieldCheck, Volume2 } from 'lucide-react'
import { useVoiceCapture } from '@/hooks/useVoiceCapture'
import {
  buildGreetingPrompt,
  createInitialAgentState,
  runStructuredPatientTurn,
} from '@/lib/agent/patientAgent'
import { speakText, stopSpeaking } from '@/lib/audio/speechSynthesis'
import { PATIENT_COPY } from '@/lib/i18n/translations'
import type {
  AgentSessionState,
  ConversationSummary,
  EscalationItem,
  PatientCase,
  TranscriptEntry,
} from '@/types/care'

interface VoiceCallViewProps {
  patients: PatientCase[]
  escalations: EscalationItem[]
  onTriggerDangerAlert: (patientId: string, symptomText: string) => void
  onCreateEscalation: (patientId: string, question: string) => void
  onMarkEscalationsDelivered: (ids: string[]) => void
  onSaveSummary: (patientId: string, summary: ConversationSummary) => void
}

export function VoiceCallView({
  patients,
  escalations,
  onTriggerDangerAlert,
  onCreateEscalation,
  onMarkEscalationsDelivered,
  onSaveSummary,
}: VoiceCallViewProps) {
  const [dialedNumber, setDialedNumber] = useState('1001')
  const [activePatientId, setActivePatientId] = useState<string | null>(null)
  const [callSeconds, setCallSeconds] = useState(0)
  const [dialError, setDialError] = useState<string | null>(null)
  const [caption, setCaption] = useState('')
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([])
  const [agentState, setAgentState] = useState<AgentSessionState | null>(null)
  const [isSpeaking, setIsSpeaking] = useState(false)

  const activePatient = patients.find((p) => p.id === activePatientId) ?? null
  const lang = activePatient?.language ?? 'en'
  const t = PATIENT_COPY[lang]
  const voice = useVoiceCapture(lang)

  useEffect(() => {
    if (!activePatientId) return
    const timer = window.setInterval(() => setCallSeconds((s) => s + 1), 1000)
    return () => window.clearInterval(timer)
  }, [activePatientId])

  useEffect(() => {
    return () => stopSpeaking()
  }, [])

  const startCall = () => {
    setDialError(null)
    const match = patients.find((p) => p.approved && p.caseNo === dialedNumber.trim())
    if (!match) {
      setDialError('No approved case found for that case number. Try 1001, 1002, or 1003.')
      return
    }

    const pendingReply = escalations.find(
      (e) => e.patientId === match.id && e.status === 'answered' && e.doctorReply,
    )
    const greeting = buildGreetingPrompt(match, match.language, pendingReply?.doctorReply)
    if (pendingReply) {
      onMarkEscalationsDelivered([pendingReply.id])
    }

    setActivePatientId(match.id)
    setCallSeconds(0)
    setAgentState(createInitialAgentState(match))
    setCaption(greeting)
    setTranscript([
      {
        role: 'agent',
        text: greeting,
        timestamp: '00:00',
      },
    ])

    speakText(greeting, match.language, {
      onStart: () => setIsSpeaking(true),
      onEnd: () => setIsSpeaking(false),
    })
  }

  const handleSpeakTurn = async () => {
    if (!activePatient) return
    stopSpeaking()

    if (voice.isListening) {
      const res = await voice.stop()
      const spoken = (res.text || voice.liveText).trim()
      if (!spoken) return

      const currentState = agentState ?? createInitialAgentState(activePatient)
      const outcome = runStructuredPatientTurn({
        patient: activePatient,
        language: activePatient.language,
        utterance: spoken,
        state: currentState,
        escalations,
      })

      setAgentState(outcome.nextState)
      setCaption(outcome.reply)
      const mmss = `${String(Math.floor(callSeconds / 60)).padStart(2, '0')}:${String(callSeconds % 60).padStart(2, '0')}`
      setTranscript((prev) => [
        ...prev,
        { role: 'patient', text: spoken, timestamp: mmss },
        { role: 'agent', text: outcome.reply, timestamp: mmss },
      ])

      if (outcome.dangerTriggered) {
        onTriggerDangerAlert(activePatient.id, spoken)
      }
      if (outcome.escalationCreated) {
        onCreateEscalation(activePatient.id, outcome.escalationCreated)
      }
      if (outcome.deliveredEscalationIds.length > 0) {
        onMarkEscalationsDelivered(outcome.deliveredEscalationIds)
      }

      speakText(outcome.reply, activePatient.language, {
        onStart: () => setIsSpeaking(true),
        onEnd: () => setIsSpeaking(false),
      })
    } else {
      await voice.start()
    }
  }

  const endCall = () => {
    stopSpeaking()
    if (activePatient && transcript.length > 0) {
      const patientMsgs = transcript.filter((entry) => entry.role === 'patient').map((entry) => entry.text)
      onSaveSummary(activePatient.id, {
        id: `call-${Date.now()}`,
        date: 'Today · Voice Call',
        channel: 'call',
        symptoms: patientMsgs[0] ?? 'Voice check-in completed',
        missed: 'Checked by voice',
        questions: patientMsgs.join('; ') || 'None',
        alerts: activePatient.status === 'Red flag' ? 'Red flag reported' : 'No alerts',
        transcript,
      })
    }
    setActivePatientId(null)
    setTranscript([])
    setCaption('')
  }

  return (
    <main className={`call-stage ${activePatient ? 'active-call' : ''}`}>
      {!activePatient ? (
        <div className="dialer-card">
          <div className="dialer-brand">
            <span className="brand-mark">
              <HeartPulse size={19} />
            </span>
            <div>
              <strong>Care companion</strong>
              <small>{t.callTitle}</small>
            </div>
          </div>

          <div className="dialer-title">
            <span className="eyebrow">VOICE-ONLY CHECK-IN</span>
            <h1>{t.enterCaseCall}</h1>
            <p>{t.callSub}</p>
          </div>

          <div className="dialer-display">
            <span>CASE NUMBER</span>
            <strong>{dialedNumber || <i>Enter number</i>}</strong>
            <button
              type="button"
              disabled={!dialedNumber}
              onClick={() => setDialedNumber((prev) => prev.slice(0, -1))}
              aria-label="Delete last digit"
            >
              <ArrowLeft size={17} />
            </button>
          </div>

          <div className="dialer-grid">
            {['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#'].map((digit) => (
              <button
                type="button"
                key={digit}
                onClick={() => setDialedNumber((prev) => (prev.length < 6 ? prev + digit : prev))}
              >
                <strong>{digit}</strong>
                <small>
                  {digit === '2'
                    ? 'ABC'
                    : digit === '3'
                      ? 'DEF'
                      : digit === '4'
                        ? 'GHI'
                        : digit === '5'
                          ? 'JKL'
                          : digit === '6'
                            ? 'MNO'
                            : digit === '7'
                              ? 'PQRS'
                              : digit === '8'
                                ? 'TUV'
                                : digit === '9'
                                  ? 'WXYZ'
                                  : ''}
                </small>
              </button>
            ))}
          </div>

          {dialError && <div className="inline-error-box">{dialError}</div>}

          <button type="button" className="call-button" onClick={startCall} disabled={!dialedNumber}>
            <Phone size={20} /> {t.callButton}
          </button>

          <p className="dialer-foot">
            <ShieldCheck size={14} /> Only approved cases can connect.
          </p>
        </div>
      ) : (
        <div className="active-call-content">
          <div className="call-top">
            <span className="live-dot" /> CONNECTED <span>·</span> DR. MEHTA&apos;S CARE COMPANION
          </div>

          <div className="call-person">
            <div className={`voice-orb ${isSpeaking || voice.isListening ? 'orb-speaking' : ''}`}>
              <span />
              <span />
              <span />
              <HeartPulse size={32} />
            </div>
            <h1>{activePatient.name}</h1>
            <span className="call-timer">
              {String(Math.floor(callSeconds / 60)).padStart(2, '0')}:
              {String(callSeconds % 60).padStart(2, '0')}
            </span>
            <span className="call-case">CASE #{activePatient.caseNo}</span>
          </div>

          <div className="live-caption">
            <span>{voice.isListening ? 'LISTENING' : 'NOW SPEAKING'}</span>
            <p>{voice.isListening ? voice.liveText || t.listeningCaption : caption}</p>
            <button
              type="button"
              onClick={() =>
                speakText(caption, activePatient.language, {
                  onStart: () => setIsSpeaking(true),
                  onEnd: () => setIsSpeaking(false),
                })
              }
            >
              <Volume2 size={15} /> Replay spoken message
            </button>
          </div>

          <button
            type="button"
            className={`speak-zone ${voice.isListening ? 'speaking' : ''}`}
            onClick={handleSpeakTurn}
          >
            <span>
              <Mic size={29} />
            </span>
            <strong>{voice.isListening ? 'Listening… Tap to send' : t.tapToSpeak}</strong>
            <small>{voice.isListening ? 'Speak clearly' : 'Wispr Flow + Speech Recognition'}</small>
          </button>

          <button type="button" className="end-call" onClick={endCall}>
            <Phone size={18} /> {t.endCall}
          </button>

          <p className="call-safety">
            <ShieldCheck size={14} /> {t.emergencyFoot}
          </p>
        </div>
      )}
    </main>
  )
}
