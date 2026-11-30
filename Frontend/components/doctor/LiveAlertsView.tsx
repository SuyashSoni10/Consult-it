'use client'

import { useState } from 'react'
import { AlertCircle, CheckCircle2, ChevronRight, Clock3 } from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
import type { EscalationView } from '@/types/care'

interface LiveAlertsViewProps {
  escalations: EscalationView[]
  onOpenCase: (patientCode: string) => void
  onUpdateEscalation: (escalationId: string, action: 'acknowledge' | 'resolve') => Promise<void>
}

export function LiveAlertsView({ escalations, onOpenCase, onUpdateEscalation }: LiveAlertsViewProps) {
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const handleAction = async (id: string, action: 'acknowledge' | 'resolve') => {
    setBusyId(id)
    setError(null)
    try {
      await onUpdateEscalation(id, action)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update escalation')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="workspace-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">CARE WORKSPACE · LIVE MONITOR</div>
          <h1>Live escalations</h1>
          <p>Clinical alerts raised by the deterministic rule engine or voice agent.</p>
        </div>
      </div>

      {error && <div className="inline-error-box">{error}</div>}

      <div className="alert-feed">
        {escalations.map((esc) => {
          const isEmergency = esc.tier.toLowerCase() === 'emergency'
          const level = isEmergency ? 'red' : 'amber'
          return (
            <div className={`alert-card ${level}`} key={esc.id}>
              <span className="alert-icon">
                {isEmergency ? <AlertCircle size={18} /> : <Clock3 size={18} />}
              </span>
              <div className="alert-content">
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <strong>{esc.name}</strong>
                  <StatusBadge status={esc.tier} />
                  <StatusBadge status={esc.status} />
                </div>
                <span>
                  {esc.patient_name} · {esc.patient_code} · Rule: {esc.rule_id} · Detected by {esc.detected_by} ·{' '}
                  {new Date(esc.created_at).toLocaleString('en-IN')}
                </span>
              </div>
              <div className="detail-header-actions">
                {esc.status === 'open' && (
                  <button
                    className="button button-outline small-button"
                    disabled={busyId === esc.id}
                    onClick={() => void handleAction(esc.id, 'acknowledge')}
                  >
                    Acknowledge
                  </button>
                )}
                {esc.status !== 'resolved' && (
                  <button
                    className="button button-primary small-button"
                    disabled={busyId === esc.id}
                    onClick={() => void handleAction(esc.id, 'resolve')}
                  >
                    Resolve
                  </button>
                )}
                <button className="button button-outline small-button" onClick={() => onOpenCase(esc.patient_code)}>
                  Review patient <ChevronRight size={14} />
                </button>
              </div>
            </div>
          )
        })}

        {escalations.length === 0 && (
          <div className="surface-card empty-state">
            <CheckCircle2 size={26} />
            <strong>All caught up</strong>
            <span>No open escalations in the database right now.</span>
          </div>
        )}
      </div>
    </div>
  )
}
