'use client'

import { useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  AudioLines,
  Bell,
  CheckCircle2,
  ChevronDown,
  CircleHelp,
  ClipboardList,
  Clock3,
  ListChecks,
  RefreshCw,
} from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
import { getCall } from '@/lib/api/consult-it'
import type { CallDetail, PatientDetail } from '@/types/care'

interface CaseDetailViewProps {
  patient: PatientDetail | null
  loading: boolean
  error: string | null
  onBack: () => void
  onRefresh: () => void
  onUpdateEscalation: (escalationId: string, action: 'acknowledge' | 'resolve') => Promise<void>
}

function formatDateTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('en-IN', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function CaseDetailView({
  patient,
  loading,
  error,
  onBack,
  onRefresh,
  onUpdateEscalation,
}: CaseDetailViewProps) {
  const [callDetails, setCallDetails] = useState<Record<string, CallDetail>>({})
  const [expandedCallIds, setExpandedCallIds] = useState<Record<string, boolean>>({})
  const [loadingCallId, setLoadingCallId] = useState<string | null>(null)
  const [busyEscId, setBusyEscId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const toggleCallTranscript = async (callId: string) => {
    const nextOpen = !expandedCallIds[callId]
    setExpandedCallIds((prev) => ({ ...prev, [callId]: nextOpen }))
    if (nextOpen && !callDetails[callId]) {
      setLoadingCallId(callId)
      try {
        const detail = await getCall(callId)
        setCallDetails((prev) => ({ ...prev, [callId]: detail }))
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'Unable to load call transcript')
      } finally {
        setLoadingCallId(null)
      }
    }
  }

  const handleEscalation = async (escId: string, action: 'acknowledge' | 'resolve') => {
    setBusyEscId(escId)
    setActionError(null)
    try {
      await onUpdateEscalation(escId, action)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update escalation')
    } finally {
      setBusyEscId(null)
    }
  }

  if (loading && !patient) {
    return (
      <div className="workspace-content detail-content">
        <div className="surface-card empty-state">
          <RefreshCw size={24} className="animate-spin" />
          <strong>Loading patient record…</strong>
        </div>
      </div>
    )
  }

  if (!patient) {
    return (
      <div className="workspace-content detail-content">
        <div className="surface-card empty-state">
          <AlertCircle size={24} />
          <strong>{error || 'Select a patient from the list.'}</strong>
          <button className="button button-outline" onClick={onBack}>
            <ArrowLeft size={15} /> Back to patients
          </button>
        </div>
      </div>
    )
  }

  const primaryEpisode = patient.episodes[0]
  const openEscalations = patient.escalations.filter((e) => e.status === 'open')

  return (
    <div className="workspace-content detail-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            PATIENT RECORD <span>/</span> {patient.code}
          </div>
          <h1>{patient.name}</h1>
          <p>
            {patient.age} yrs · {patient.sex} · Language: {patient.language.toUpperCase()}
            {patient.phones.length > 0 ? ` · ${patient.phones.join(', ')}` : ''}
          </p>
        </div>
        <div className="detail-header-actions">
          <button className="button button-outline" onClick={onBack}>
            <ArrowLeft size={15} /> Back
          </button>
          <button className="button button-outline" onClick={onRefresh} disabled={loading}>
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} /> Refresh
          </button>
          <StatusBadge status={openEscalations.length > 0 ? 'Needs attention' : 'On track'} />
        </div>
      </div>

      {(error || actionError) && <div className="inline-error-box">{error || actionError}</div>}

      <div className="case-identity">
        <span className="identity-label">PATIENT ID</span>
        <strong>{patient.code}</strong>
        <span className="identity-divider" />
        <span className="identity-label">ALLERGIES</span>
        <strong>{patient.allergies.length > 0 ? patient.allergies.join(', ') : 'None recorded'}</strong>
        <span className="identity-divider" />
        <span className="identity-label">COMORBIDITIES</span>
        <strong>{patient.comorbidities.length > 0 ? patient.comorbidities.join(', ') : 'None recorded'}</strong>
        <span className="identity-spacer" />
        {primaryEpisode && (
          <span className="identity-phase">
            <Activity size={15} /> Day {primaryEpisode.day_number} · {primaryEpisode.phases[0] ?? primaryEpisode.condition}
          </span>
        )}
      </div>

      {patient.episodes.map((ep) => (
        <section className="surface-card timeline-card" key={ep.plan_id} style={{ marginBottom: 16 }}>
          <div className="timeline-top">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <Activity size={17} />
                </span>
                <h3>{ep.condition}</h3>
              </div>
              <span className="timeline-days">
                Day <b>{ep.day_number}</b> since {ep.anchor}
              </span>
            </div>
          </div>
          <p className="brief-copy">
            <strong>Diagnosis:</strong> {ep.diagnosis}
            {ep.procedure ? ` · Procedure: ${ep.procedure}` : ''} · Template: {ep.template_id}
          </p>
          {ep.phases.length > 0 && (
            <div className="phase-cards">
              {ep.phases.map((phaseName, idx) => (
                <div className="phase-card active" key={`${ep.plan_id}-${idx}`}>
                  <span className="phase-step">CURRENT PHASE</span>
                  <strong>{phaseName}</strong>
                </div>
              ))}
            </div>
          )}
        </section>
      ))}

      <div className="detail-grid">
        <div className="detail-column">
          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <Bell size={17} />
                </span>
                <h3>Escalations</h3>
              </div>
              <span className="badge count-badge">{openEscalations.length} open</span>
            </div>

            {patient.escalations.length === 0 && (
              <div className="empty-inline">
                <CheckCircle2 size={18} /> No escalations recorded for this patient.
              </div>
            )}

            {patient.escalations.map((esc) => {
              const isEmergency = esc.tier.toLowerCase() === 'emergency'
              return (
                <div className={`alert-card ${isEmergency ? 'red' : 'amber'}`} key={esc.id}>
                  <div className="alert-icon">
                    {isEmergency ? <AlertCircle size={17} /> : <Clock3 size={17} />}
                  </div>
                  <div className="alert-content">
                    <strong>
                      {esc.name} ({esc.tier})
                    </strong>
                    <span>
                      {formatDateTime(esc.created_at)} · Rule: {esc.rule_id} · Status: {esc.status}
                    </span>
                  </div>
                  <div className="detail-header-actions">
                    {esc.status === 'open' && (
                      <button
                        className="button button-outline small-button"
                        disabled={busyEscId === esc.id}
                        onClick={() => void handleEscalation(esc.id, 'acknowledge')}
                      >
                        Acknowledge
                      </button>
                    )}
                    {esc.status !== 'resolved' && (
                      <button
                        className="button button-primary small-button"
                        disabled={busyEscId === esc.id}
                        onClick={() => void handleEscalation(esc.id, 'resolve')}
                      >
                        Resolve
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <AudioLines size={17} />
                </span>
                <h3>Call transcripts</h3>
              </div>
              <span className="badge count-badge">{patient.calls.length} calls</span>
            </div>
            <div className="summary-stack">
              {patient.calls.length === 0 ? (
                <div className="empty-inline">No calls recorded yet. Try starting a call in Voice Call Mode.</div>
              ) : (
                patient.calls.map((call) => {
                  const isExpanded = Boolean(expandedCallIds[call.id])
                  const detail = callDetails[call.id]
                  return (
                    <article className="summary-card" key={call.id}>
                      <div className="summary-date">
                        <span>
                          {formatDateTime(call.started_at)} · {call.direction} · {call.turns} turns
                        </span>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          <StatusBadge status={call.status} />
                          <button
                            className="icon-btn"
                            onClick={() => void toggleCallTranscript(call.id)}
                            aria-label="Toggle transcript"
                          >
                            <ChevronDown size={16} />
                          </button>
                        </div>
                      </div>
                      {call.summary && (
                        <p className="brief-copy" style={{ margin: '6px 0' }}>
                          {call.summary}
                        </p>
                      )}
                      {isExpanded && (
                        <div className="transcript-expanded">
                          {loadingCallId === call.id && <p className="transcript-line">Loading transcript…</p>}
                          {detail?.transcript.map((turn) => (
                            <p key={turn.seq} className="transcript-line">
                              <strong>{turn.speaker.toUpperCase()}:</strong> {turn.text}
                              {turn.stt_confidence !== null && (
                                <small className="text-muted"> ({Math.round(turn.stt_confidence * 100)}% STT)</small>
                              )}
                            </p>
                          ))}
                        </div>
                      )}
                      <button className="text-action" onClick={() => void toggleCallTranscript(call.id)}>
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
                <h3>Prescriptions</h3>
              </div>
            </div>
            {patient.episodes.flatMap((ep) => ep.prescriptions).length === 0 ? (
              <div className="empty-inline">No prescriptions listed.</div>
            ) : (
              patient.episodes.flatMap((ep) =>
                ep.prescriptions.map((rx, idx) => (
                  <div className="medicine-row" key={`${ep.plan_id}-rx-${idx}`}>
                    <span className="medicine-icon">
                      <Activity size={16} />
                    </span>
                    <div className="medicine-info">
                      <strong>{rx}</strong>
                      <span>{ep.condition}</span>
                    </div>
                  </div>
                )),
              )
            )}
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <ListChecks size={17} />
                </span>
                <h3>Recorded readings & symptoms</h3>
              </div>
              <span className="badge count-badge">{patient.readings.length}</span>
            </div>
            {patient.readings.length === 0 ? (
              <div className="empty-inline">No readings recorded yet.</div>
            ) : (
              patient.readings.slice(0, 15).map((r, idx) => (
                <div className="medicine-row" key={`${r.parameter}-${r.at}-${idx}`}>
                  <div className="medicine-info">
                    <strong>{r.name}</strong>
                    <span>{formatDateTime(r.at)}</span>
                  </div>
                  <span className="badge status-neutral">{r.value}</span>
                </div>
              ))
            )}
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <Activity size={17} />
                </span>
                <h3>Medication doses logged</h3>
              </div>
            </div>
            {patient.doses.length === 0 ? (
              <div className="empty-inline">No doses reported on calls yet.</div>
            ) : (
              patient.doses.slice(0, 12).map((d, idx) => (
                <div className="medicine-row" key={`${d.prescription_id}-${d.at}-${idx}`}>
                  <div className="medicine-info">
                    <strong>{d.prescription_id}</strong>
                    <span>{formatDateTime(d.at)}</span>
                  </div>
                  <StatusBadge status={d.status} />
                </div>
              ))
            )}
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <CircleHelp size={17} />
                </span>
                <h3>Unanswered questions</h3>
              </div>
            </div>
            {patient.unanswered.length === 0 ? (
              <div className="empty-inline">No unanswered questions logged.</div>
            ) : (
              patient.unanswered.map((q, idx) => (
                <div className="escalation-card" key={`${q.call_id}-${idx}`}>
                  <span className="escalation-label">{formatDateTime(q.at)}</span>
                  <p>“{q.question}”</p>
                </div>
              ))
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
