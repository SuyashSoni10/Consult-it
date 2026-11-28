export type AppMode = 'doctor' | 'patient' | 'call'
export type DoctorView = 'patients' | 'consult' | 'detail' | 'alerts'
export type Language = 'en' | 'hi'
export type CaseStatus = 'On track' | 'Needs attention' | 'Red flag' | 'Closed'
export type Severity = 'Mild' | 'Moderate' | 'Severe'

export interface Medicine {
  id: string
  name: string
  purpose: string
  dose: string
  dosesPerDay: number
  timings: string[]
  startDay: number
  endDay: number
  takenSlots: string[]
}

export interface Phase {
  id: string
  name: string
  lengthDays: number
  checks: string[]
}

export interface LabTest {
  id: string
  name: string
  instructions: string
  dueDay: number
  completed: boolean
}

export interface DangerSign {
  id: string
  symptom: string
  keywords: string[]
  emergencyInstruction: string
}

export interface AlertItem {
  id: string
  text: string
  level: 'red' | 'amber'
  time: string
  acknowledged: boolean
}

export interface EscalationItem {
  id: string
  patientId: string
  question: string
  status: 'open' | 'answered' | 'delivered'
  doctorReply?: string
  createdAt: string
  answeredAt?: string
}

export interface TranscriptEntry {
  role: 'patient' | 'agent'
  text: string
  timestamp: string
}

export interface ConversationSummary {
  id: string
  date: string
  channel: 'app' | 'call'
  symptoms: string
  missed: string
  questions: string
  alerts: string
  transcript: TranscriptEntry[]
}

export interface AgentSessionState {
  dangerChecked: boolean
  phaseChecksRemaining: string[]
  pendingClarification: boolean
}

export interface PatientCase {
  id: string
  name: string
  age: number
  phone: string
  language: Language
  condition: string
  severity: Severity
  precautions: string
  caseNo: string
  pin: string
  approved: boolean
  day: number
  tenure: number
  phases: Phase[]
  checkInFrequency: 'Daily' | 'Twice Weekly' | 'Weekly'
  status: CaseStatus
  caregiverName?: string
  caregiverPhone?: string
  guardianName?: string
  guardianPhone?: string
  remarks: string
  tips: string[]
  medicines: Medicine[]
  labTests: LabTest[]
  dangerSigns: DangerSign[]
  alerts: AlertItem[]
  summaries: ConversationSummary[]
  appointment: string
}

export interface ConsultationDraft {
  patientMode: 'new' | 'existing'
  existingPatientId: string
  name: string
  age: string
  phone: string
  language: Language
  caregiverName: string
  caregiverPhone: string
  guardianName: string
  guardianPhone: string
  diagnosis: string
  severity: Severity
  precautions: string
  dangerSigns: DangerSign[]
  medicines: Medicine[]
  labTests: LabTest[]
  remarks: string
  appointment: string
  carePlanPreset: 'acute' | 'cardiac' | 'pregnancy' | 'custom'
  tenureDays: number
  checkInFrequency: 'Daily' | 'Twice Weekly' | 'Weekly'
  phases: Phase[]
}
