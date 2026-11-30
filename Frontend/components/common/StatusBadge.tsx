import { AlertCircle, CheckCircle2, Clock3, Lock } from 'lucide-react'
import type { CaseStatus } from '@/types/care'

export function statusBadgeClass(status: CaseStatus): string {
  if (status === 'On track') return 'status-green'
  if (status === 'Needs attention') return 'status-amber'
  if (status === 'Closed') return 'status-neutral'
  return 'status-red'
}

export function StatusBadge({ status }: { status: CaseStatus }) {
  return (
    <span className={`badge ${statusBadgeClass(status)}`}>
      {status === 'On track' && <CheckCircle2 size={13} />}
      {status === 'Needs attention' && <Clock3 size={13} />}
      {status === 'Red flag' && <AlertCircle size={13} />}
      {status === 'Closed' && <Lock size={13} />}
      {status}
    </span>
  )
}
