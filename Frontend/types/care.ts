export type AppMode = 'doctor' | 'patient' | 'call'
export type DoctorView = 'patients' | 'consult' | 'detail' | 'alerts'
export type Language = 'en' | 'hi'
export type SpeechMode = 'gnani' | 'browser' | 'off'

export interface Capabilities {
  hospital_name: string
  emergency_number: string
  timezone: string
  llm_provider: string
  llm_ready: boolean
  speech_ready: boolean
}

export interface PatientSummary {
  code: string
  name: string
  language: string
  conditions: string[]
  open_escalations: number
  last_call_at: string | null
}

export interface EpisodeView {
  plan_id: string
  condition: string
  template_id: string
  diagnosis: string
  procedure: string | null
  day_number: number
  anchor: string
  phases: string[]
  prescriptions: string[]
}

export interface ReadingView {
  at: string
  parameter: string
  name: string
  value: string
  call_id: string | null
}

export interface DoseView {
  at: string
  prescription_id: string
  status: string
}

export interface CallSummary {
  id: string
  started_at: string
  ended_at: string | null
  direction: string
  status: string
  identified_by: string
  summary: string | null
  turns: number
  patient_code: string | null
  patient_name: string | null
}

export interface EscalationView {
  id: string
  created_at: string
  tier: string
  rule_id: string
  name: string
  status: string
  detected_by: string
  call_id: string | null
  patient_code: string
  patient_name: string
}

export interface QuestionView {
  at: string
  question: string
  call_id: string
}

export interface PatientDetail extends PatientSummary {
  age: number
  sex: string
  phones: string[]
  allergies: string[]
  comorbidities: string[]
  episodes: EpisodeView[]
  readings: ReadingView[]
  doses: DoseView[]
  calls: CallSummary[]
  escalations: EscalationView[]
  unanswered: QuestionView[]
}

export interface TurnView {
  seq: number
  speaker: string
  text: string
  at: string
  language: string | null
  stt_confidence: number | null
  plan_refs: Array<Record<string, string>>
}

export interface CallDetail extends CallSummary {
  caller_number: string | null
  language: string | null
  transcript: TurnView[]
  escalations: EscalationView[]
  readings: ReadingView[]
}

export interface CarePlanOption {
  id: string
  version: number
  name: string
  status: string
}

export interface VariantGroupView {
  id: string
  name: string
  question: string
  required: boolean
  multiple: boolean
  options: Array<{ id: string; name: string }>
}

export interface PlanEventRequirement {
  event: string
  label: string
  main: string
}

export interface Requirements {
  id: string
  version: number
  name: string
  duration_days: number
  languages: string[]
  anchor: string
  events: PlanEventRequirement[]
  variant_groups: VariantGroupView[]
  contact_roles: string[]
}

export interface EnrolmentOptions {
  plans: CarePlanOption[]
  drug_classes: Array<{ id: string; name: string }>
  comorbidities: Array<{ id: string; name: string }>
  routes: string[]
  timezone: string
}

export interface NewPatientPayload {
  profile: Record<string, unknown>
  plan: Record<string, unknown>
  recovery_day?: number | null
}

export interface EnrolResult {
  ok: boolean
  patient_code: string | null
  plan_id: string | null
  problems: string[]
}

export interface AgentReply {
  call_id: string
  reply: string
  language: string
  identified: boolean
  patient_code: string | null
  end_call: boolean
  transfer_to: string | null
  escalations: Array<Record<string, unknown>>
}

export interface AudioReply extends AgentReply {
  transcript: string
  audio_b64: string | null
}

export interface EndedCall {
  call_id: string
  summary: string | null
}

export interface CallContextSnapshot {
  identified: boolean
  language?: string
  system_prompt: string | null
  profile: Record<string, unknown> | null
  episodes: Array<{ template: string; plan: Record<string, unknown> }>
  spoken_rules?: string[]
}

export interface TranscriptEntry {
  role: 'patient' | 'agent' | 'system'
  text: string
  timestamp: string
  meta?: string
}
