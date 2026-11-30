'use client'

import {
  Activity,
  Bell,
  CalendarDays,
  ChevronRight,
  CircleHelp,
  Mic,
  Phone,
  Plus,
  RefreshCw,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
import type { CallSummary, EscalationView, PatientSummary } from '@/types/care'

interface PatientsListViewProps {
  patients: PatientSummary[]
  calls: CallSummary[]
  escalations: EscalationView[]
  loading: boolean
  filter: string
  setFilter: (value: string) => void
  query: string
  voiceNotice: string
  onDismissVoice: () => void
  onRefresh: () => void
  onOpenCase: (patientCode: string) => void
  onNewConsultation: () => void
}

function formatDateTime(value: string | null): string {
  if (!value) return 'No calls yet'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('en-IN', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function PatientsListView({
  patients,
  calls,
  escalations,
  loading,
  filter,
  setFilter,
  query,
  voiceNotice,
  onDismissVoice,
  onRefresh,
  onOpenCase,
  onNewConsultation,
}: PatientsListViewProps) {
  const filtered = patients.filter((p) => {
    const hasOpenAlert = p.open_escalations > 0
    const matchesStatus =
      filter === 'All' || (filter === 'Open alerts' && hasOpenAlert) || (filter === 'On track' && !hasOpenAlert)
    const haystack = `${p.name} ${p.code} ${p.conditions.join(' ')}`.toLowerCase()
    return matchesStatus && haystack.includes(query.toLowerCase())
  })

  const attentionCount = patients.filter((p) => p.open_escalations > 0).length
  const totalOpenEscalations = escalations.filter((e) => e.status === 'open').length

  return (
    <div className="workspace-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">DOCTOR WORKSPACE · OVERVIEW</div>
          <h1>
            Care team workspace <span className="wave">✳</span>
          </h1>
          <p>Live patient episodes, call transcripts, readings, and clinical escalations from Consult-it.</p>
        </div>
        <div className="detail-header-actions">
          <button className="button button-outline" onClick={onRefresh} disabled={loading}>
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} /> Refresh
          </button>
          <button className="button button-primary mobile-new" onClick={onNewConsultation}>
            <Plus size={16} /> Enrol patient
          </button>
        </div>
      </div>

      {voiceNotice && (
        <div className="voice-command-result">
          <Mic size={16} />
          <span>{voiceNotice}</span>
          <button className="icon-btn" onClick={onDismissVoice} aria-label="Dismiss voice command">
            <X size={15} />
          </button>
        </div>
      )}

      <div className="metric-grid">
        <div className="metric-card">
          <span className="metric-icon mint">
            <Users size={18} />
          </span>
          <div>
            <small>Enrolled patients</small>
            <strong>{String(patients.length).padStart(2, '0')}</strong>
          </div>
          <span className="metric-note">Active in database</span>
        </div>

        <div className="metric-card">
          <span className="metric-icon rose">
            <Bell size={18} />
          </span>
          <div>
            <small>Need attention</small>
            <strong>{String(attentionCount).padStart(2, '0')}</strong>
          </div>
          <span className="metric-note muted">Patients with open alerts</span>
        </div>

        <div className="metric-card">
          <span className="metric-icon blue">
            <CalendarDays size={18} />
          </span>
          <div>
            <small>Recent calls</small>
            <strong>{String(calls.length).padStart(2, '0')}</strong>
          </div>
          <span className="metric-note">Stored transcripts</span>
        </div>

        <div className="metric-card">
          <span className="metric-icon amber">
            <Activity size={18} />
          </span>
          <div>
            <small>Open escalations</small>
            <strong>{String(totalOpenEscalations).padStart(2, '0')}</strong>
          </div>
          <span className="metric-note muted">Awaiting review</span>
        </div>
      </div>

      <div className="patients-heading">
        <div>
          <h2>Patients</h2>
          <p>Active recovery plans and latest helpline activity</p>
        </div>
        <button className="button button-outline" onClick={onNewConsultation}>
          <Plus size={15} /> Add patient
        </button>
      </div>

      <div className="filter-row">
        {['All', 'Open alerts', 'On track'].map((tab) => (
          <button
            key={tab}
            className={`filter-chip ${filter === tab ? 'active' : ''}`}
            onClick={() => setFilter(tab)}
          >
            {tab}
            {tab === 'Open alerts' && attentionCount > 0 && <i className="filter-dot" />}
          </button>
        ))}
        <span className="result-count">{filtered.length} patients</span>
      </div>

      <div className="patient-list">
        {filtered.map((p, index) => {
          const status = p.open_escalations > 0 ? 'Needs attention' : 'On track'
          return (
            <article className="patient-row" key={p.code}>
              <div className={`patient-avatar avatar-${index % 3}`}>
                {p.name
                  .split(' ')
                  .map((n) => n[0])
                  .join('')
                  .slice(0, 2)}
              </div>

              <div className="patient-primary">
                <div className="patient-name-line">
                  <h3>{p.name}</h3>
                  <StatusBadge status={status} />
                </div>
                <p>
                  {p.code} <span>·</span> {p.conditions.join(', ') || 'No active plan'} <span>·</span>{' '}
                  {p.language.toUpperCase()}
                </p>
              </div>

              <div className="journey-progress">
                <div className="progress-label">
                  <span>Last call</span>
                  <b>{formatDateTime(p.last_call_at)}</b>
                </div>
                <span className="phase-label">{p.conditions[0] ?? 'Awaiting care plan'}</span>
              </div>

              <div className="patient-counts">
                <div>
                  <Bell size={14} />
                  <b>{p.open_escalations}</b>
                  <span>alerts</span>
                </div>
                <div>
                  <CircleHelp size={14} />
                  <b>{p.conditions.length}</b>
                  <span>plans</span>
                </div>
              </div>

              <button className="button button-outline open-case" onClick={() => onOpenCase(p.code)}>
                Open case <ChevronRight size={14} />
              </button>
            </article>
          )
        })}

        {!loading && filtered.length === 0 && (
          <div className="empty-state">No patients match your current filter.</div>
        )}
      </div>

      {calls.length > 0 && (
        <section className="surface-card" style={{ marginTop: 20 }}>
          <div className="section-title">
            <div className="section-title-left">
              <span className="section-icon">
                <Phone size={17} />
              </span>
              <h3>Recent helpline calls</h3>
            </div>
            <span className="badge count-badge">{calls.length} logged</span>
          </div>
          <div className="summary-stack">
            {calls.slice(0, 6).map((call) => (
              <article className="summary-card" key={call.id}>
                <div className="summary-date">
                  <span>
                    {call.patient_name ?? 'Unidentified caller'}
                    {call.patient_code ? ` · ${call.patient_code}` : ''} · {call.direction} · {call.turns} turns
                  </span>
                  <StatusBadge status={call.status} />
                </div>
                <p className="brief-copy" style={{ margin: '6px 0' }}>
                  {call.summary || `Started ${formatDateTime(call.started_at)}`}
                </p>
                {call.patient_code && (
                  <button className="text-action" onClick={() => onOpenCase(call.patient_code!)}>
                    Open patient record <ChevronRight size={13} />
                  </button>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      <div className="bottom-note">
        <ShieldCheck size={15} /> Urgency is evaluated deterministically by the backend clinical rule engine; transcripts are append-only.
      </div>
    </div>
  )
}
