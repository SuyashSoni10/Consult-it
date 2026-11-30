import { AlertCircle, CheckCircle2, Clock3, Lock } from 'lucide-react'

export type BadgeTone = 'On track' | 'Needs attention' | 'Red flag' | 'Closed' | string

export function statusBadgeClass(status: BadgeTone): string {
  const s = status.toLowerCase()
  if (s === 'on track' || s === 'resolved' || s === 'completed' || s === 'routine') return 'status-green'
  if (s === 'needs attention' || s === 'open' || s === 'acknowledged' || s === 'urgent' || s === 'in_progress') {
    return 'status-amber'
  }
  if (s === 'closed' || s === 'no_answer') return 'status-neutral'
  return 'status-red'
}

export function StatusBadge({ status }: { status: BadgeTone }) {
  const s = status.toLowerCase()
  return (
    <span className={`badge ${statusBadgeClass(status)}`}>
      {(s === 'on track' || s === 'resolved' || s === 'completed') && <CheckCircle2 size={13} />}
      {(s === 'needs attention' || s === 'open' || s === 'acknowledged' || s === 'urgent' || s === 'in_progress') && (
        <Clock3 size={13} />
      )}
      {(s === 'red flag' || s === 'emergency' || s === 'failed') && <AlertCircle size={13} />}
      {(s === 'closed' || s === 'no_answer') && <Lock size={13} />}
      {status}
    </span>
  )
}
