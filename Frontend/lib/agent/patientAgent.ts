import { getActivePhase } from '@/lib/data/seed'
import type {
  AgentSessionState,
  ConsultationDraft,
  EscalationItem,
  Language,
  PatientCase,
} from '@/types/care'

export interface AgentTurnOutcome {
  reply: string
  dangerTriggered: boolean
  escalationCreated?: string
  markedMedicineIndices: number[]
  deliveredEscalationIds: string[]
  nextState: AgentSessionState
}

function localizeEmergencyInstruction(instruction: string, language: Language): string {
  if (language === 'hi' && instruction.toLowerCase().includes('108')) {
    return 'यह गंभीर लक्षण हो सकता है। तुरंत 108 पर कॉल करें या नजदीकी अस्पताल जाएं। मैं अभी डॉ. मेहता को अलर्ट भेज रहा हूँ।'
  }
  return instruction
}

export function createInitialAgentState(patient: PatientCase): AgentSessionState {
  const activePhase = getActivePhase(patient)
  return {
    dangerChecked: false,
    phaseChecksRemaining: [...activePhase.checks],
    pendingClarification: false,
  }
}

export function buildGreetingPrompt(patient: PatientCase, language: Language, pendingReply?: string): string {
  const phase = getActivePhase(patient)
  const firstDanger = patient.dangerSigns[0]?.symptom ?? 'any severe symptoms'

  if (language === 'hi') {
    const replyPrefix = pendingReply ? `डॉ. मेहता का जवाब आया है: ${pendingReply} ` : ''
    return `${replyPrefix}नमस्ते ${patient.name.split(' ')[0]} जी। आज आपके ${patient.tenure} दिन के प्लान का दिन ${patient.day} है। क्या आपको आज ${firstDanger} जैसी कोई परेशानी महसूस हो रही है?`
  }

  const replyPrefix = pendingReply ? `Dr. Mehta replied to your question: ${pendingReply} ` : ''
  return `${replyPrefix}Hello ${patient.name.split(' ')[0]}. Today is Day ${patient.day} of ${patient.tenure} in your ${phase.name} phase. Are you experiencing ${firstDanger.toLowerCase()} today?`
}

/**
 * Structured 5-stage Patient Agent:
 * 1) Pre-turn deterministic danger-sign check before answering
 * 2) Pending answered doctor escalation readout
 * 3) Grounded Q&A using ONLY approved brief, prescription, remarks & phase
 * 4) Clarifying follow-up on vague symptoms
 * 5) Out-of-scope escalation instead of guessing
 */
export function runStructuredPatientTurn(params: {
  patient: PatientCase
  language: Language
  utterance: string
  state: AgentSessionState
  escalations: EscalationItem[]
}): AgentTurnOutcome {
  const { patient, language, utterance, state, escalations } = params
  const text = utterance.trim()
  const lower = text.toLowerCase()
  const activePhase = getActivePhase(patient)

  // Stage 0: Check every utterance against case danger signs before answering
  for (const sign of patient.dangerSigns) {
    const matched = sign.keywords.some((kw) => lower.includes(kw.toLowerCase())) || lower.includes(sign.symptom.toLowerCase())
    if (matched) {
      return {
        reply: localizeEmergencyInstruction(sign.emergencyInstruction, language),
        dangerTriggered: true,
        markedMedicineIndices: [],
        deliveredEscalationIds: [],
        nextState: { ...state, dangerChecked: true, pendingClarification: false },
      }
    }
  }

  // Stage 1: Deliver any answered doctor escalations not yet read
  const answeredToDeliver = escalations.filter(
    (esc) => esc.patientId === patient.id && esc.status === 'answered' && esc.doctorReply,
  )
  const deliveredIds = answeredToDeliver.map((esc) => esc.id)
  const doctorPrefix =
    answeredToDeliver.length > 0
      ? language === 'hi'
        ? `डॉ. मेहता का जवाब: ${answeredToDeliver[0].doctorReply}। `
        : `Doctor's reply: ${answeredToDeliver[0].doctorReply}. `
      : ''

  // Stage 2: Out-of-scope clinical decision (changing dose, stopping meds, new meds) -> escalate
  const outOfScopeKeywords = [
    'stop',
    'skip',
    'double',
    'change dose',
    'increase',
    'reduce',
    'another medicine',
    'painkiller',
    'बंद',
    'बदल',
    'कम कर',
    'बढ़ा',
  ]
  if (outOfScopeKeywords.some((kw) => lower.includes(kw))) {
    const reply =
      language === 'hi'
        ? `${doctorPrefix}मैं अपनी तरफ से दवाई बदलने या बंद करने की सलाह नहीं दे सकता। मैं आपका सवाल डॉ. मेहता को भेज रहा हूँ और जवाब आते ही आपको सुनाऊंगा।`
        : `${doctorPrefix}I cannot change or stop your medicine. I am sending your question to Dr. Mehta now and will read their reply to you as soon as it arrives.`
    return {
      reply,
      dangerTriggered: false,
      escalationCreated: text,
      markedMedicineIndices: [],
      deliveredEscalationIds: deliveredIds,
      nextState: { ...state, pendingClarification: false },
    }
  }

  // Stage 3A: Medicine purpose / why / when query grounded in approved prescription
  const medQueryKeywords = ['why', 'tablet', 'medicine', 'pill', 'dose', 'when', 'take', 'क्यों', 'गोली', 'दवा', 'कब']
  if (medQueryKeywords.some((kw) => lower.includes(kw)) && !lower.includes('took') && !lower.includes('ली')) {
    const med = patient.medicines[0]
    if (!med) {
      return {
        reply:
          language === 'hi'
            ? `${doctorPrefix}आपके प्लान में अभी कोई दवाई दर्ज नहीं है। मैं यह सवाल डॉ. मेहता से पूछ लेता हूँ।`
            : `${doctorPrefix}I do not see a medicine listed yet. Let me check with Dr. Mehta for you.`,
        dangerTriggered: false,
        escalationCreated: text,
        markedMedicineIndices: [],
        deliveredEscalationIds: deliveredIds,
        nextState: state,
      }
    }
    const timings = med.timings.join(', ')
    const reply =
      language === 'hi'
        ? `${doctorPrefix}आपकी ${med.name} की गोली (${med.dose}) ${med.purpose} के लिए है। इसे ${timings} पर लें। क्या आपने आज की खुराक ले ली है?`
        : `${doctorPrefix}You take ${med.name}, ${med.dose}, because it ${med.purpose.toLowerCase()}. Your schedule is ${timings}. Did you take today's dose?`
    return {
      reply,
      dangerTriggered: false,
      markedMedicineIndices: [],
      deliveredEscalationIds: deliveredIds,
      nextState: { ...state, pendingClarification: false },
    }
  }

  // Stage 3B: Patient confirms taking medicine
  if (['took', 'taken', 'done', 'had my', 'ले ली', 'खा ली'].some((kw) => lower.includes(kw))) {
    const firstPendingIdx = patient.medicines.findIndex((m) => m.takenSlots.length < m.timings.length)
    const targetIdx = firstPendingIdx >= 0 ? firstPendingIdx : 0
    const medName = patient.medicines[targetIdx]?.name ?? 'medicine'
    const reply =
      language === 'hi'
        ? `${doctorPrefix}बहुत अच्छा। मैंने ${medName} को आज ली गई के रूप में दर्ज कर दिया है। ${patient.precautions}`
        : `${doctorPrefix}Great job. I marked ${medName} as taken for today. Remember: ${patient.precautions}`
    return {
      reply,
      dangerTriggered: false,
      markedMedicineIndices: patient.medicines.length > 0 ? [targetIdx] : [],
      deliveredEscalationIds: deliveredIds,
      nextState: { ...state, pendingClarification: false },
    }
  }

  // Stage 3C: Vague answer -> ask 1 clarifying follow-up before guessing
  const vagueKeywords = ['weird', 'not well', 'unwell', 'tired', 'something', 'maybe', 'अजीब', 'थकान', 'पता नहीं', 'थोड़ा']
  if (vagueKeywords.some((kw) => lower.includes(kw)) && !state.pendingClarification) {
    const reply =
      language === 'hi'
        ? `${doctorPrefix}कृपया थोड़ा साफ बताएं—आपको शरीर के किस हिस्से में और कब से तकलीफ महसूस हो रही है?`
        : `${doctorPrefix}Could you tell me a little more—where exactly do you feel discomfort, and when did it start?`
    return {
      reply,
      dangerTriggered: false,
      markedMedicineIndices: [],
      deliveredEscalationIds: deliveredIds,
      nextState: { ...state, pendingClarification: true },
    }
  }

  // Stage 3D: Normal check-in progression (danger check -> phase check -> remarks reminder)
  const nextCheck = state.phaseChecksRemaining[0]
  if (!state.dangerChecked && (lower.includes('no') || lower.includes('fine') || lower.includes('good') || lower.includes('ठीक') || lower.includes('नहीं'))) {
    const checkPrompt = nextCheck
      ? language === 'hi'
        ? `${doctorPrefix}यह सुनकर अच्छा लगा। आपके ${activePhase.name} चरण के लिए अगला सवाल: क्या ${nextCheck} से जुड़ी कोई बात है?`
        : `${doctorPrefix}Glad to hear that. For your ${activePhase.name} phase, how is your ${nextCheck.toLowerCase()} today?`
      : language === 'hi'
        ? `${doctorPrefix}बहुत अच्छा। डॉ. मेहता की सलाह याद रखें: ${patient.remarks}`
        : `${doctorPrefix}That is good to hear. Please follow Dr. Mehta's note: ${patient.remarks}`
    return {
      reply: checkPrompt,
      dangerTriggered: false,
      markedMedicineIndices: [],
      deliveredEscalationIds: deliveredIds,
      nextState: {
        dangerChecked: true,
        phaseChecksRemaining: state.phaseChecksRemaining.slice(1),
        pendingClarification: false,
      },
    }
  }

  // Fallback for unknown clinical queries: escalate rather than guessing
  const fallbackReply =
    language === 'hi'
      ? `${doctorPrefix}मैं पूरी सुरक्षा के लिए यह बात डॉ. मेहता से पूछूंगा। आपका सवाल भेज दिया गया है।`
      : `${doctorPrefix}To keep you safe, I will ask Dr. Mehta about this rather than guessing. I have sent your question to the doctor.`
  return {
    reply: fallbackReply,
    dangerTriggered: false,
    escalationCreated: text,
    markedMedicineIndices: [],
    deliveredEscalationIds: deliveredIds,
    nextState: { ...state, pendingClarification: false },
  }
}

export function extractConsultationFromTranscript(
  transcript: string,
  current: ConsultationDraft,
): Partial<ConsultationDraft> {
  const lower = transcript.toLowerCase()
  const isPregnancy = lower.includes('pregnan') || lower.includes('prenatal')
  const isCold = lower.includes('cold') || lower.includes('cough') || lower.includes('hostel')

  if (isPregnancy) {
    return {
      diagnosis: 'Prenatal & Postnatal Care',
      severity: 'Mild',
      precautions: 'Stay hydrated, take folic acid daily, and report swelling or bleeding immediately.',
      remarks: 'Rest comfortably, stay hydrated, and track daily baby movements.',
      appointment: current.appointment || '2026-12-15',
      carePlanPreset: 'pregnancy',
      tenureDays: 192,
    }
  }

  if (isCold) {
    return {
      diagnosis: 'Common Cold',
      severity: 'Mild',
      precautions: 'Stay hydrated, rest well, and watch for high fever or breathing trouble.',
      remarks: 'Warm water gargles and steam inhalation twice daily.',
      appointment: current.appointment || '2026-12-07',
      carePlanPreset: 'acute',
      tenureDays: 20,
    }
  }

  return {
    diagnosis: current.diagnosis || 'Heart care follow-up',
    severity: 'Moderate',
    precautions: current.precautions || 'Limit salt, take medicines on time, and avoid sudden exertion.',
    remarks:
      current.remarks ||
      'Patient reports mild afternoon tiredness. Continue low-salt meals and a 15-minute morning walk.',
    appointment: current.appointment || '2026-12-12',
  }
}
