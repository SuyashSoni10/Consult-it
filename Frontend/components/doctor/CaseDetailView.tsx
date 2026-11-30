'use client'

import { useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  AudioLines,
  Bell,
  CalendarDays,
  CheckCircle2,
  ChevronDown,
  CircleHelp,
  ClipboardList,
  Clock3,
  ListChecks,
  Mic,
  Plus,
  Send,
  Sparkles,
  X,
} from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
import { useVoiceCapture } from '@/hooks/useVoiceCapture'
import { getActivePhase } from '@/lib/data/seed'
import type { EscalationItem, PatientCase } from '@/types/care'

interface CaseDetailViewProps {
  patient: PatientCase
  escalations: EscalationItem[]
  onBack: () => void
  onUpdatePatient: (id: string, updater: (p: PatientCase) => PatientCase) => void
  onAnswerEscalation: (escalationId: string, replyText: string) => void
}

export function CaseDetailView({
  patient,
  escalations,
  onBack,
  onUpdatePatient,
  onAnswerEscalation,
}: CaseDetailViewProps) {
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({})
  const [expandedSummaryIds, setExpandedSummaryIds] = useState<Record<string, boolean>>({})
  const [showExtendModal, setShowExtendModal] = useState(false)
  const [extendDays, setExtendDays] = useState('14')
  const [newDangerSymptom, setNewDangerSymptom] = useState('')
  const [newDangerInstruction, setNewDangerInstruction] = useState('')
  const [addingDanger, setAddingDanger] = useState(false)

  const replyVoice = useVoiceCapture('en')
  const activePhase = getActivePhase(patient)
  const patientEscalations = escalations.filter((e) => e.patientId === patient.id)
  const openEscalations = patientEscalations.filter((e) => e.status === 'open')

  const toggleSummary = (id: string) =>
    setExpandedSummaryIds((prev) => ({ ...prev, [id]: !prev[id] }))

  const handleVoiceReply = async (escId: string) => {
    if (replyVoice.isListening) {
      const res = await replyVoice.stop()
      const spoken = (res.text || replyVoice.liveText).trim()
      if (spoken) {
        setReplyDrafts((prev) => ({ ...prev, [escId]: spoken }))
      }
    } else {
      await replyVoice.start()
    }
  }

  const handleAddDangerSign = () => {
    if (!newDangerSymptom.trim() || !newDangerInstruction.trim()) return
    onUpdatePatient(patient.id, (p) => ({
      ...p,
      dangerSigns: [
        ...p.dangerSigns,
        {
          id: `ds-${Date.now()}`,
          symptom: newDangerSymptom.trim(),
          keywords: [newDangerSymptom.trim().toLowerCase()],
          emergencyInstruction: newDangerInstruction.trim(),
        },
      ],
    }))
    setNewDangerSymptom('')
    setNewDangerInstruction('')
    setAddingDanger(false)
  }

  return (
    <div className="workspace-content detail-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            PATIENT JOURNEYS <span>/</span> CASE #{patient.caseNo}
          </div>
          <h1>{patient.name}</h1>
          <p>
            {patient.age} years <span>·</span> {patient.condition} <span>·</span> Language:{' '}
            {patient.language === 'hi' ? 'Hindi' : 'English'}
          </p>
        </div>
        <div className="detail-header-actions">
          <button className="button button-outline" onClick={onBack}>
            <ArrowLeft size={15} /> Back
          </button>
          <StatusBadge status={patient.status} />
          <button className="button button-outline" onClick={() => setShowExtendModal(true)}>
            <Plus size={15} /> Extend tenure
          </button>
          <button
            className="button button-outline"
            disabled={patient.status === 'Closed'}
            onClick={() => onUpdatePatient(patient.id, (p) => ({ ...p, status: 'Closed' }))}
          >
            {patient.status === 'Closed' ? 'Tenure closed' : 'Close tenure'}
          </button>
        </div>
      </div>

      <div className="case-identity">
        <span className="identity-label">CASE NUMBER</span>
        <strong>#{patient.caseNo}</strong>
        <span className="identity-divider" />
        <span className="identity-label">PATIENT PIN</span>
        <strong>{patient.pin}</strong>
        <span className="identity-divider" />
        <span className="identity-label">CHECK-IN</span>
        <strong>{patient.checkInFrequency}</strong>
        <span className="identity-spacer" />
        <span className="identity-phase">
          <Activity size={15} /> {activePhase.name}
        </span>
      </div>

      <section className="surface-card timeline-card">
        <div className="timeline-top">
          <div className="section-title">
            <div className="section-title-left">
              <span className="section-icon">
                <Activity size={17} />
              </span>
              <h3>Care plan timeline</h3>
            </div>
            <span className="timeline-days">
              Day <b>{patient.day}</b> of {patient.tenure}
            </span>
          </div>
        </div>
        <div className="progress-track timeline-track">
          <i style={{ width: `${Math.min(100, (patient.day / Math.max(1, patient.tenure)) * 100)}%` }} />
        </div>
        <div className="phase-cards">
          {patient.phases.map((phase, idx) => {
            const isCurrent = phase.id === activePhase.id
            return (
              <div className={`phase-card ${isCurrent ? 'active' : ''}`} key={phase.id}>
                <span className="phase-step">
                  {String(idx + 1).padStart(2, '0')} · {isCurrent ? 'CURRENT' : `${phase.lengthDays} DAYS`}
                </span>
                <strong>{phase.name}</strong>
                <span>Checks: {phase.checks.join(' · ')}</span>
              </div>
            )
          })}
        </div>
      </section>

      <div className="detail-grid">
        <div className="detail-column">
          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <Bell size={17} />
                </span>
                <h3>Real-time alerts</h3>
              </div>
              <span className="badge count-badge">
                {patient.alerts.filter((a) => !a.acknowledged).length} active
              </span>
            </div>

            {patient.alerts.length === 0 && (
              <div className="empty-inline">
                <CheckCircle2 size={18} /> No active alerts. Patient is doing well.
              </div>
            )}

            {patient.alerts.map((alert) => (
              <div className={`alert-card ${alert.level}`} key={alert.id}>
                <div className="alert-icon">
                  {alert.level === 'red' ? <AlertCircle size={17} /> : <Clock3 size={17} />}
                </div>
                <div className="alert-content">
                  <strong>{alert.text}</strong>
                  <span>
                    {alert.time} · {alert.level === 'red' ? 'Red flag' : 'Needs attention'}
                  </span>
                </div>
                {alert.acknowledged ? (
                  <span className="badge status-green">Acknowledged</span>
                ) : (
                  <button
                    className="button button-outline small-button"
                    onClick={() =>
                      onUpdatePatient(patient.id, (p) => ({
                        ...p,
                        alerts: p.alerts.map((a) => (a.id === alert.id ? { ...a, acknowledged: true } : a)),
                      }))
                    }
                  >
                    Acknowledge
                  </button>
                )}
              </div>
            ))}
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <CircleHelp size={17} />
                </span>
                <h3>Escalated questions</h3>
              </div>
              <span className="badge count-badge">{openEscalations.length} open</span>
            </div>

            {patientEscalations.length === 0 && (
              <div className="empty-inline">
                <CheckCircle2 size={18} /> No escalated questions.
              </div>
            )}

            <div className="summary-stack">
              {patientEscalations.map((esc) => {
                const draftText = replyDrafts[esc.id] ?? ''
                return (
                  <div className="escalation-card" key={esc.id}>
                    <span className="escalation-label">
                      PATIENT QUESTION · {esc.createdAt.toUpperCase()} · {esc.status.toUpperCase()}
                    </span>
                    <p>“{esc.question}”</p>
                    {esc.status === 'open' ? (
                      <div className="reply-row">
                        <input
                          value={draftText}
                          onChange={(e) => setReplyDrafts((prev) => ({ ...prev, [esc.id]: e.target.value }))}
                          placeholder="Reply by voice or type clear guidance…"
                        />
                        <button
                          type="button"
                          className={`icon-btn ${replyVoice.isListening ? 'text-red-600' : ''}`}
                          title="Reply by voice"
                          onClick={() => handleVoiceReply(esc.id)}
                        >
                          <Mic size={16} />
                        </button>
                        <button
                          type="button"
                          className="button button-primary small-button"
                          onClick={() => {
                            if (!draftText.trim()) return
                            onAnswerEscalation(esc.id, draftText.trim())
                            setReplyDrafts((prev) => ({ ...prev, [esc.id]: '' }))
                          }}
                        >
                          <Send size={14} /> Send reply
                        </button>
                      </div>
                    ) : (
                      <div className="remark-highlight">
                        <CheckCircle2 size={15} />
                        <span>Doctor reply: “{esc.doctorReply}”</span>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <AudioLines size={17} />
                </span>
                <h3>Conversation summaries</h3>
              </div>
            </div>
            <div className="summary-stack">
              {patient.summaries.length === 0 ? (
                <div className="empty-inline">Conversation summaries appear after each patient check-in.</div>
              ) : (
                patient.summaries.map((summary) => {
                  const isExpanded = Boolean(expandedSummaryIds[summary.id])
                  return (
                    <article className="summary-card" key={summary.id}>
                      <div className="summary-date">
                        <span>
                          {summary.date} · {summary.channel === 'call' ? 'Voice Call' : 'Patient App'}
                        </span>
                        <button
                          className="icon-btn"
                          onClick={() => toggleSummary(summary.id)}
                          aria-label="Toggle transcript"
                        >
                          <ChevronDown size={16} />
                        </button>
                      </div>
                      <div className="summary-facts">
                        <div>
                          <small>SYMPTOMS REPORTED</small>
                          <span>{summary.symptoms}</span>
                        </div>
                        <div>
                          <small>DOSES MISSED</small>
                          <span>{summary.missed}</span>
                        </div>
                        <div>
                          <small>QUESTIONS ASKED</small>
                          <span>{summary.questions}</span>
                        </div>
                        <div>
                          <small>ALERTS</small>
                          <span>{summary.alerts}</span>
                        </div>
                      </div>
                      {isExpanded && (
                        <div className="transcript-expanded">
                          {summary.transcript.map((entry, idx) => (
                            <p key={idx} className="transcript-line">
                              <strong>{entry.role === 'agent' ? 'Agent' : patient.name.split(' ')[0]}:</strong>{' '}
                              {entry.text}
                            </p>
                          ))}
                        </div>
                      )}
                      <button className="text-action" onClick={() => toggleSummary(summary.id)}>
                        {isExpanded ? 'Hide' : 'Expand'} full transcript <ChevronDown size={13} />
                      </button>
                    </article>
                  )
                })
              )}
            </div>
          </section>
        </div>

        <div className="detail-column">
          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <ClipboardList size={17} />
                </span>
                <h3>Condition brief & remarks</h3>
              </div>
            </div>
            <div className="brief-label">DIAGNOSIS & SEVERITY</div>
            <h4>
              {patient.condition} · {patient.severity}
            </h4>
            <p className="brief-copy">{patient.precautions}</p>
            <div className="brief-label">DOCTOR’S REMARKS & PATIENT SUGGESTIONS</div>
            <div className="remark-highlight">
              <Sparkles size={15} />
              <span>{patient.remarks || patient.tips.join(' · ')}</span>
            </div>
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <Activity size={17} />
                </span>
                <h3>Active medicines</h3>
              </div>
              <span className="light-label">TODAY</span>
            </div>
            {patient.medicines.map((m) => {
              const allTaken = m.takenSlots.length >= m.timings.length
              return (
                <div className="medicine-row" key={m.id}>
                  <span className="medicine-icon">
                    <Activity size={16} />
                  </span>
                  <div className="medicine-info">
                    <strong>
                      {m.name} · {m.dose}
                    </strong>
                    <span>{m.purpose}</span>
                  </div>
                  <span className="medicine-time">{m.timings.join(', ')}</span>
                  <span className={`badge ${allTaken ? 'status-green' : 'status-amber'}`}>
                    {allTaken ? 'Taken' : 'Pending'}
                  </span>
                </div>
              )
            })}
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <ListChecks size={17} />
                </span>
                <h3>Lab tests</h3>
              </div>
            </div>
            {patient.labTests.length === 0 ? (
              <div className="empty-inline">No lab tests scheduled.</div>
            ) : (
              patient.labTests.map((lab) => (
                <label className="lab-check" key={lab.id}>
                  <input
                    type="checkbox"
                    checked={lab.completed}
                    onChange={() =>
                      onUpdatePatient(patient.id, (p) => ({
                        ...p,
                        labTests: p.labTests.map((item) =>
                          item.id === lab.id ? { ...item, completed: !item.completed } : item,
                        ),
                      }))
                    }
                  />
                  <span>{lab.name}</span>
                  <small>Day {lab.dueDay}</small>
                </label>
              ))
            )}
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <AlertCircle size={17} />
                </span>
                <h3>Danger signs</h3>
              </div>
            </div>
            <div className="danger-sign-list">
              {patient.dangerSigns.map((sign) => (
                <div className="danger-sign" key={sign.id}>
                  <span className="danger-bullet" />
                  <span>
                    <strong>{sign.symptom}</strong> — {sign.emergencyInstruction}
                  </span>
                  <button
                    className="icon-btn"
                    title="Remove"
                    onClick={() =>
                      onUpdatePatient(patient.id, (p) => ({
                        ...p,
                        dangerSigns: p.dangerSigns.filter((d) => d.id !== sign.id),
                      }))
                    }
                  >
                    <X size={14} />
                  </button>
                </div>
              ))}
              {addingDanger ? (
                <div className="danger-row">
                  <input
                    value={newDangerSymptom}
                    onChange={(e) => setNewDangerSymptom(e.target.value)}
                    placeholder="Symptom"
                  />
                  <input
                    value={newDangerInstruction}
                    onChange={(e) => setNewDangerInstruction(e.target.value)}
                    placeholder="Emergency instruction"
                  />
                  <button className="icon-btn" onClick={handleAddDangerSign} aria-label="Save danger sign">
                    <CheckCircle2 size={15} />
                  </button>
                </div>
              ) : (
                <button className="text-action" onClick={() => setAddingDanger(true)}>
                  <Plus size={14} /> Add danger sign
                </button>
              )}
            </div>
          </section>
        </div>
      </div>

      {showExtendModal && (
        <div
          className="modal-backdrop"
          role="presentation"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setShowExtendModal(false)
          }}
        >
          <div className="modal" role="dialog" aria-modal="true" aria-labelledby="extend-title">
            <button className="icon-btn modal-close" onClick={() => setShowExtendModal(false)} aria-label="Close">
              <X size={17} />
            </button>
            <span className="modal-icon">
              <CalendarDays size={20} />
            </span>
            <h2 id="extend-title">Extend care plan</h2>
            <p>Add additional days to {patient.name}&apos;s active care plan.</p>
            <label className="field-label">
              Additional days
              <input
                type="number"
                min="1"
                value={extendDays}
                onChange={(e) => setExtendDays(e.target.value)}
              />
            </label>
            <div className="modal-actions">
              <button className="button button-outline" onClick={() => setShowExtendModal(false)}>
                Cancel
              </button>
              <button
                className="button button-primary"
                onClick={() => {
                  const extra = Number(extendDays) || 0
                  if (extra > 0) {
                    onUpdatePatient(patient.id, (p) => ({
                      ...p,
                      tenure: p.tenure + extra,
                      status: p.status === 'Closed' ? 'On track' : p.status,
                    }))
                  }
                  setShowExtendModal(false)
                }}
              >
                Extend tenure
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
