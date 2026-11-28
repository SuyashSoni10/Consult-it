'use client'

import {
  Activity,
  ArrowDownLeft,
  Bell,
  CalendarDays,
  ChevronRight,
  CircleHelp,
  Mic,
  Plus,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
import { getActivePhase } from '@/lib/data/seed'
import type { EscalationItem, PatientCase } from '@/types/care'

interface PatientsListViewProps {
  patients: PatientCase[]
  escalations: EscalationItem[]
  filter: string
  setFilter: (value: string) => void
  query: string
  voiceNotice: string
  onDismissVoice: () => void
  onOpenCase: (patientId: string) => void
  onNewConsultation: () => void
}

export function PatientsListView({
  patients,
  escalations,
  filter,
  setFilter,
  query,
  voiceNotice,
  onDismissVoice,
  onOpenCase,
  onNewConsultation,
}: PatientsListViewProps) {
  const filtered = patients.filter((p) => {
    const matchesStatus = filter === 'All' || p.status === filter
    const matchesSearch = `${p.name} ${p.condition} ${p.caseNo}`.toLowerCase().includes(query.toLowerCase())
    return matchesStatus && matchesSearch
  })

  const openEscCountFor = (patientId: string) =>
    escalations.filter((esc) => esc.patientId === patientId && esc.status === 'open').length

  const totalOpenEscalations = escalations.filter((esc) => esc.status === 'open').length
  const attentionCount = patients.filter((p) => p.status === 'Needs attention' || p.status === 'Red flag').length
  const checkInsLogged = patients.reduce((sum, p) => sum + p.summaries.length, 0)

  return (
    <div className="workspace-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">DOCTOR WORKSPACE · OVERVIEW</div>
          <h1>
            Good morning, Dr. Mehta <span className="wave">✳</span>
          </h1>
          <p>Monitor patient care journeys, active alerts, and open questions.</p>
        </div>
        <button className="button button-primary mobile-new" onClick={onNewConsultation}>
          <Plus size={16} /> New consultation
        </button>
      </div>

      {voiceNotice && (
        <div className="voice-command-result">
          <Mic size={16} />
          <span>{voiceNotice}</span>
          <button
            onClick={() => {
              onDismissVoice()
              onOpenCase('ravi')
            }}
          >
            Open Ravi&apos;s case <ArrowDownLeft size={14} />
          </button>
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
            <small>Active cases</small>
            <strong>{String(patients.filter((p) => p.status !== 'Closed').length).padStart(2, '0')}</strong>
          </div>
          <span className="metric-note">Approved plans</span>
        </div>

        <div className="metric-card">
          <span className="metric-icon rose">
            <Bell size={18} />
          </span>
          <div>
            <small>Need attention</small>
            <strong>{String(attentionCount).padStart(2, '0')}</strong>
          </div>
          <span className="metric-note muted">Amber or red flag</span>
        </div>

        <div className="metric-card">
          <span className="metric-icon blue">
            <CalendarDays size={18} />
          </span>
          <div>
            <small>Check-in summaries</small>
            <strong>{String(checkInsLogged).padStart(2, '0')}</strong>
          </div>
          <span className="metric-note">Recorded</span>
        </div>

        <div className="metric-card">
          <span className="metric-icon amber">
            <Activity size={18} />
          </span>
          <div>
            <small>Open escalations</small>
            <strong>{String(totalOpenEscalations).padStart(2, '0')}</strong>
          </div>
          <span className="metric-note muted">Awaiting your reply</span>
        </div>
      </div>

      <div className="patients-heading">
        <div>
          <h2>Patient journeys</h2>
          <p>Care plans, active phases, and live clinical status</p>
        </div>
        <button className="button button-outline" onClick={onNewConsultation}>
          <Plus size={15} /> Add patient
        </button>
      </div>

      <div className="filter-row">
        {['All', 'Red flag', 'Needs attention', 'On track', 'Closed'].map((tab) => (
          <button
            key={tab}
            className={`filter-chip ${filter === tab ? 'active' : ''}`}
            onClick={() => setFilter(tab)}
          >
            {tab}
            {tab === 'Red flag' && patients.some((p) => p.status === 'Red flag') && <i className="filter-dot" />}
          </button>
        ))}
        <span className="result-count">{filtered.length} patients</span>
      </div>

      <div className="patient-list">
        {filtered.map((p, index) => {
          const activePhase = getActivePhase(p)
          const unreadAlerts = p.alerts.filter((a) => !a.acknowledged).length
          const openEsc = openEscCountFor(p.id)
          const pct = Math.min(100, Math.round((p.day / Math.max(1, p.tenure)) * 100))

          return (
            <article className="patient-row" key={p.id}>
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
                  <StatusBadge status={p.status} />
                </div>
                <p>
                  {p.age} yrs <span>·</span> {p.condition} <span>·</span> Case #{p.caseNo}
                </p>
              </div>

              <div className="journey-progress">
                <div className="progress-label">
                  <span>Care plan</span>
                  <b>
                    Day {p.day} <span>of {p.tenure}</span>
                  </b>
                </div>
                <div className="progress-track">
                  <i style={{ width: `${pct}%` }} />
                </div>
                <span className="phase-label">{activePhase.name}</span>
              </div>

              <div className="patient-counts">
                <div>
                  <Bell size={14} />
                  <b>{unreadAlerts}</b>
                  <span>alerts</span>
                </div>
                <div>
                  <CircleHelp size={14} />
                  <b>{openEsc}</b>
                  <span>open</span>
                </div>
              </div>

              <button className="button button-outline open-case" onClick={() => onOpenCase(p.id)}>
                Open case <ChevronRight size={14} />
              </button>
            </article>
          )
        })}

        {filtered.length === 0 && <div className="empty-state">No patients match your current filter.</div>}
      </div>

      <div className="bottom-note">
        <ShieldCheck size={15} /> Nothing is visible to patients until the doctor explicitly approves the case.
      </div>
    </div>
  )
}
