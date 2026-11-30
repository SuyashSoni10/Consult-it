import type {
  AgentReply,
  AudioReply,
  CallContextSnapshot,
  CallDetail,
  CallSummary,
  Capabilities,
  EndedCall,
  EnrolmentOptions,
  EnrolResult,
  EscalationView,
  NewPatientPayload,
  PatientDetail,
  PatientSummary,
  Requirements,
} from '@/types/care'

const PROXY_BASE = '/api/backend'

export class ApiError extends Error {
  status: number
  problems: string[]

  constructor(status: number, message: string, problems: string[] = []) {
    super(message)
    this.status = status
    this.problems = problems
  }
}

async function parseError(res: Response): Promise<ApiError> {
  let detail: unknown = res.statusText
  try {
    const body = (await res.json()) as { detail?: unknown }
    detail = body.detail ?? body
  } catch {
    // keep statusText
  }

  if (Array.isArray(detail)) {
    const problems = detail.map((item) =>
      typeof item === 'string'
        ? item
        : typeof item === 'object' && item !== null && 'msg' in item
          ? String((item as { msg: unknown }).msg)
          : JSON.stringify(item),
    )
    return new ApiError(res.status, problems.join(' · ') || res.statusText, problems)
  }

  const message = typeof detail === 'string' ? detail : JSON.stringify(detail)
  return new ApiError(res.status, message, [message])
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${PROXY_BASE}${path}`, {
    ...init,
    cache: 'no-store',
  })
  if (!res.ok) {
    throw await parseError(res)
  }
  return (await res.json()) as T
}

export async function getCapabilities(): Promise<Capabilities> {
  return requestJson<Capabilities>('/api/capabilities')
}

export async function listPatients(): Promise<PatientSummary[]> {
  return requestJson<PatientSummary[]>('/api/patients')
}

export async function getPatient(code: string): Promise<PatientDetail> {
  return requestJson<PatientDetail>(`/api/patients/${encodeURIComponent(code)}`)
}

export async function getEnrolmentOptions(): Promise<EnrolmentOptions> {
  return requestJson<EnrolmentOptions>('/api/enrolment/options')
}

export async function getCarePlanRequirements(templateId: string): Promise<Requirements> {
  return requestJson<Requirements>(`/api/care-plans/${encodeURIComponent(templateId)}/requirements`)
}

export async function enrolPatient(payload: NewPatientPayload): Promise<EnrolResult> {
  return requestJson<EnrolResult>('/api/patients', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function listCalls(limit = 30): Promise<CallSummary[]> {
  return requestJson<CallSummary[]>(`/api/calls?limit=${limit}`)
}

export async function getCall(callId: string): Promise<CallDetail> {
  return requestJson<CallDetail>(`/api/calls/${encodeURIComponent(callId)}`)
}

export async function listEscalations(status: 'open' | 'acknowledged' | 'resolved' | 'all' = 'open'): Promise<EscalationView[]> {
  const query = status === 'all' ? '' : `?status=${encodeURIComponent(status)}`
  return requestJson<EscalationView[]>(`/api/escalations${query}`)
}

export async function updateEscalation(
  escalationId: string,
  action: 'acknowledge' | 'resolve',
): Promise<{ status: string }> {
  return requestJson<{ status: string }>(
    `/api/escalations/${encodeURIComponent(escalationId)}/${action}`,
    { method: 'POST' },
  )
}

export async function startVoiceCall(payload: {
  direction?: 'inbound' | 'outbound'
  caller_number?: string | null
  patient_code?: string | null
  provider?: string
  language?: string | null
}): Promise<AgentReply> {
  return requestJson<AgentReply>('/voice/calls', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      direction: payload.direction ?? 'inbound',
      caller_number: payload.caller_number ?? null,
      patient_code: payload.patient_code ?? null,
      provider: payload.provider ?? 'web',
      language: payload.language ?? null,
    }),
  })
}

export async function sendVoiceTurn(
  callId: string,
  payload: { text: string; language?: string | null; stt_confidence?: number | null },
): Promise<AgentReply> {
  return requestJson<AgentReply>(`/voice/calls/${encodeURIComponent(callId)}/turns`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function sendVoiceAudio(
  callId: string,
  wavBlob: Blob,
  language?: string | null,
): Promise<AudioReply> {
  const query = language ? `?language=${encodeURIComponent(language)}` : ''
  return requestJson<AudioReply>(`/voice/calls/${encodeURIComponent(callId)}/audio${query}`, {
    method: 'POST',
    headers: { 'Content-Type': 'audio/wav' },
    body: wavBlob,
  })
}

export async function synthesizeSpeech(text: string, language?: string | null): Promise<Blob> {
  const res = await fetch(`${PROXY_BASE}/voice/speak`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, language: language ?? null }),
    cache: 'no-store',
  })
  if (!res.ok) {
    throw await parseError(res)
  }
  return res.blob()
}

export async function getCallContext(callId: string): Promise<CallContextSnapshot> {
  return requestJson<CallContextSnapshot>(`/voice/calls/${encodeURIComponent(callId)}/context`)
}

export async function endVoiceCall(
  callId: string,
  status: 'completed' | 'no_answer' | 'failed' = 'completed',
): Promise<EndedCall> {
  return requestJson<EndedCall>(`/voice/calls/${encodeURIComponent(callId)}/end`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  })
}
