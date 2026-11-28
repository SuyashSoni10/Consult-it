'use client'

import { AlertCircle, CheckCircle2, ChevronRight, Clock3 } from 'lucide-react'
import type { PatientCase } from '@/types/care'

interface LiveAlertsViewProps {
  patients: PatientCase[]
  onOpenCase: (patientId: string) => void
}

export function LiveAlertsView({ patients, onOpenCase }: LiveAlertsViewProps) {
  const activeAlerts = patients
    .flatMap((p) => p.alerts.map((alert) => ({ ...alert, patient: p })))
    .filter((a) => !a.acknowledged)

  return (
    <div className="workspace-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">CARE WORKSPACE · LIVE MONITOR</div>
          <h1>Live alerts</h1>
          <p>Red-flag danger signals and follow-up notices requiring attention.</p>
        </div>
      </div>

      <div className="alert-feed">
        {activeAlerts.map((alert) => (
          <div className={`alert-card ${alert.level}`} key={alert.id}>
            <span className="alert-icon">
              {alert.level === 'red' ? <AlertCircle size={18} /> : <Clock3 size={18} />}
            </span>
            <div className="alert-content">
              <strong>{alert.text}</strong>
              <span>
                {alert.patient.name} · Case #{alert.patient.caseNo} · {alert.time}
              </span>
            </div>
            <button className="button button-outline small-button" onClick={() => onOpenCase(alert.patient.id)}>
              Review case <ChevronRight size={14} />
            </button>
          </div>
        ))}

        {activeAlerts.length === 0 && (
          <div className="surface-card empty-state">
            <CheckCircle2 size={26} />
            <strong>All caught up</strong>
            <span>No active patient alerts right now.</span>
          </div>
        )}
      </div>
    </div>
  )
}
