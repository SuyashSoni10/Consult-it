import type { ConsultationDraft, EscalationItem, PatientCase, Phase } from '@/types/care'

export const DEFAULT_TIMING_SLOTS = ['08:00 AM', '02:00 PM', '08:00 PM', '10:00 PM']

export function buildTimingsForDoseCount(dosesPerDay: number): string[] {
  const clamped = Math.max(1, Math.min(4, dosesPerDay))
  if (clamped === 1) return ['08:00 AM']
  if (clamped === 2) return ['08:00 AM', '08:00 PM']
  if (clamped === 3) return ['08:00 AM', '02:00 PM', '08:00 PM']
  return DEFAULT_TIMING_SLOTS
}

export const CARE_PLAN_PRESETS: Record<
  'acute' | 'cardiac' | 'pregnancy' | 'custom',
  { label: string; subtitle: string; tenureDays: number; frequency: 'Daily' | 'Twice Weekly' | 'Weekly'; phases: Phase[] }
> = {
  acute: {
    label: 'Common Cold / Acute',
    subtitle: '20–30 days',
    tenureDays: 25,
    frequency: 'Daily',
    phases: [
      { id: 'p-acute-1', name: 'Symptom relief', lengthDays: 7, checks: ['Fever check', 'Throat & cough', 'Hydration'] },
      { id: 'p-acute-2', name: 'Recovery', lengthDays: 18, checks: ['Energy level', 'Medicine completion'] },
    ],
  },
  cardiac: {
    label: 'Cardiac / Chronic',
    subtitle: '6–12 months',
    tenureDays: 180,
    frequency: 'Daily',
    phases: [
      { id: 'p-card-1', name: 'Stabilization', lengthDays: 30, checks: ['Chest pain screen', 'Blood pressure', 'Medicine adherence'] },
      { id: 'p-card-2', name: 'Maintenance', lengthDays: 150, checks: ['Light activity', 'Blood pressure', 'Refill check'] },
    ],
  },
  pregnancy: {
    label: 'Pregnancy',
    subtitle: '5m prenatal + 6w postnatal',
    tenureDays: 192,
    frequency: 'Twice Weekly',
    phases: [
      { id: 'p-preg-1', name: 'Prenatal care', lengthDays: 150, checks: ['Swelling', 'Bleeding', "Baby's movement"] },
      { id: 'p-preg-2', name: 'Postnatal care', lengthDays: 42, checks: ['Fever', 'Bleeding', 'Feeding'] },
    ],
  },
  custom: {
    label: 'Custom',
    subtitle: 'Set your own',
    tenureDays: 30,
    frequency: 'Daily',
    phases: [{ id: 'p-cust-1', name: 'Phase 1', lengthDays: 30, checks: ['Daily symptom check'] }],
  },
}

export const CONDITION_SUGGESTIONS: Array<{ keywords: string[]; tips: string[] }> = [
  {
    keywords: ['heart', 'cardiac', 'bp', 'hypertension', 'chest'],
    tips: [
      'Limit salt and fried foods in daily meals',
      'Take a slow 15-minute walk after breakfast if comfortable',
      'Avoid lifting heavy weights or sudden exertion',
    ],
  },
  {
    keywords: ['pregnan', 'prenatal', 'postnatal', 'maternity'],
    tips: [
      'Stay well hydrated and rest on your left side when tired',
      'Monitor swelling in face or hands and track daily baby movement',
      'Do not miss iron or folic acid doses after meals',
    ],
  },
  {
    keywords: ['cold', 'fever', 'cough', 'viral', 'throat'],
    tips: [
      'Keep a bottle of warm water nearby throughout the day',
      'Do warm saltwater gargles and steam inhalation twice daily',
      'Rest well between classes or work and avoid cold drinks',
    ],
  },
]

export function suggestTipsForCondition(diagnosis: string, age?: number): string[] {
  const normalized = diagnosis.toLowerCase()
  const matched = CONDITION_SUGGESTIONS.find((entry) =>
    entry.keywords.some((kw) => normalized.includes(kw)),
  )
  const baseTips = matched
    ? [...matched.tips]
    : [
        'Take prescribed doses on time after food unless told otherwise',
        'Drink adequate water and record any new symptoms',
        'Contact the clinic promptly if symptoms worsen',
      ]
  if (age && age <= 22 && normalized.includes('cold')) {
    baseTips.push('If staying in a hostel, wear a mask in shared rooms and rest')
  }
  return baseTips
}

export function getActivePhase(patient: Pick<PatientCase, 'day' | 'phases'>): Phase {
  let accumulated = 0
  for (const phase of patient.phases) {
    accumulated += phase.lengthDays
    if (patient.day <= accumulated) return phase
  }
  return patient.phases[patient.phases.length - 1] ?? {
    id: 'default-phase',
    name: 'Active Care',
    lengthDays: 30,
    checks: ['Symptom check', 'Medicine adherence'],
  }
}

export const SEEDED_PATIENTS: PatientCase[] = [
  {
    id: 'ravi',
    name: 'Ravi Sharma',
    age: 58,
    phone: '+91 98110 22334',
    language: 'hi',
    condition: 'Heart Care',
    severity: 'Moderate',
    precautions: 'Low-salt diet, avoid sudden heavy exertion, and take medicines on time.',
    caseNo: '1001',
    pin: '1234',
    approved: true,
    day: 14,
    tenure: 60,
    phases: [
      {
        id: 'ravi-p1',
        name: 'Stabilization',
        lengthDays: 20,
        checks: ['Chest pain screen', 'Breathlessness check', 'Medicine adherence'],
      },
      {
        id: 'ravi-p2',
        name: 'Maintenance',
        lengthDays: 40,
        checks: ['Gentle morning walk', 'Blood pressure reading', 'Medicine adherence'],
      },
    ],
    checkInFrequency: 'Daily',
    status: 'On track',
    caregiverName: 'Meera Sharma',
    caregiverPhone: '+91 98110 22335',
    remarks: 'Low-salt meals and a gentle 15-minute morning walk. Avoid heavy exertion.',
    tips: [
      'Limit salt & fried foods in daily meals',
      'Take a slow 15-min walk after breakfast',
      'Watch for chest pain or sudden breathlessness',
    ],
    medicines: [
      {
        id: 'ravi-m1',
        name: 'Aspirin 75 mg',
        purpose: 'Keeps blood flowing smoothly to protect your heart',
        dose: '1 tablet (75 mg)',
        dosesPerDay: 1,
        timings: ['08:00 AM'],
        startDay: 1,
        endDay: 60,
        takenSlots: [],
      },
      {
        id: 'ravi-m2',
        name: 'Atorvastatin 10 mg',
        purpose: 'Helps protect your heart and keep cholesterol controlled',
        dose: '1 tablet (10 mg)',
        dosesPerDay: 1,
        timings: ['08:00 PM'],
        startDay: 1,
        endDay: 60,
        takenSlots: [],
      },
    ],
    labTests: [
      { id: 'ravi-l1', name: 'Blood pressure reading', instructions: 'Check morning BP before tablet', dueDay: 15, completed: false },
      { id: 'ravi-l2', name: 'Lipid profile blood work', instructions: 'Fasting sample before Dec 12 visit', dueDay: 28, completed: false },
    ],
    dangerSigns: [
      {
        id: 'ravi-d1',
        symptom: 'Chest pain',
        keywords: ['chest pain', 'pain in chest', 'tightness in chest', 'heart pain', 'सीने में दर्द', 'छाती में दर्द', 'सीने में भारीपन'],
        emergencyInstruction: 'Call 108 or go to the nearest hospital now.',
      },
    ],
    alerts: [],
    summaries: [
      {
        id: 'ravi-s1',
        date: 'Today · 9:10 AM',
        channel: 'app',
        symptoms: 'Mild fatigue after walking; no chest pain',
        missed: 'None',
        questions: 'Can I take my morning tablet with tea?',
        alerts: 'No alerts',
        transcript: [
          { role: 'agent', text: 'Namaste Ravi ji, Day 14 of 60. Do you have any chest pain today?', timestamp: '09:08 AM' },
          { role: 'patient', text: 'No chest pain, just slight tiredness after walking. Can I take my medicine with tea?', timestamp: '09:09 AM' },
          { role: 'agent', text: 'Glad there is no chest pain. Please take your morning tablet with plain water after breakfast, not with hot tea.', timestamp: '09:10 AM' },
        ],
      },
    ],
    appointment: '2026-12-12',
  },
  {
    id: 'sunita',
    name: 'Sunita Patel',
    age: 26,
    phone: '+91 98220 44556',
    language: 'hi',
    condition: 'Pregnancy',
    severity: 'Mild',
    precautions: 'Stay hydrated, attend scheduled prenatal checks, and watch for swelling or bleeding.',
    caseNo: '1002',
    pin: '2345',
    approved: true,
    day: 36,
    tenure: 192,
    phases: [
      {
        id: 'sunita-p1',
        name: 'Prenatal care (5 months)',
        lengthDays: 150,
        checks: ['Swelling', 'Bleeding', "Baby's movement"],
      },
      {
        id: 'sunita-p2',
        name: 'Postnatal care (6 weeks)',
        lengthDays: 42,
        checks: ['Fever check', 'Bleeding', 'Feeding support'],
      },
    ],
    checkInFrequency: 'Twice Weekly',
    status: 'Needs attention',
    caregiverName: 'Asha Patel',
    caregiverPhone: '+91 98220 44557',
    remarks: 'Encourage hydration, iron-rich foods, and regular prenatal check-ins.',
    tips: [
      'Notice any sudden swelling in your face or hands',
      'Report any bleeding immediately',
      "Track your baby's movements each day",
    ],
    medicines: [
      {
        id: 'sunita-m1',
        name: 'Folic Acid 5 mg',
        purpose: "Supports your baby's healthy growth",
        dose: '1 tablet',
        dosesPerDay: 1,
        timings: ['09:00 AM'],
        startDay: 1,
        endDay: 150,
        takenSlots: [],
      },
    ],
    labTests: [
      { id: 'sunita-l1', name: 'Hemoglobin & blood sugar check', instructions: 'Bring report to Dec 8 appointment', dueDay: 40, completed: false },
    ],
    dangerSigns: [
      {
        id: 'sunita-d1',
        symptom: 'Bleeding, severe swelling, or reduced baby movement',
        keywords: ['bleeding', 'severe swelling', 'reduced movement', 'baby not moving', 'खून', 'सूजन', 'बच्चे की हलचल'],
        emergencyInstruction: 'Call 108 or go to the nearest maternity hospital immediately.',
      },
    ],
    alerts: [
      { id: 'sunita-a1', text: 'Missed scheduled check-in yesterday', level: 'amber', time: 'Yesterday, 4:30 PM', acknowledged: false },
    ],
    summaries: [
      {
        id: 'sunita-s1',
        date: 'Yesterday · 4:30 PM',
        channel: 'call',
        symptoms: 'Mild morning nausea; no bleeding',
        missed: 'None',
        questions: 'Is mild swelling in feet normal?',
        alerts: 'Escalated question to Dr. Mehta',
        transcript: [
          { role: 'agent', text: 'Namaste Sunita ji. Are you having any bleeding or reduced baby movement?', timestamp: '04:28 PM' },
          { role: 'patient', text: 'No bleeding. Is mild swelling in my feet normal?', timestamp: '04:29 PM' },
          { role: 'agent', text: 'I am sending this question to Dr. Mehta so you get safe advice. You will hear their reply soon.', timestamp: '04:30 PM' },
        ],
      },
    ],
    appointment: '2026-12-08',
  },
  {
    id: 'aman',
    name: 'Aman Kumar',
    age: 19,
    phone: '+91 98330 66778',
    language: 'en',
    condition: 'Common Cold',
    severity: 'Mild',
    precautions: 'Rest well in hostel, stay hydrated, and watch for high fever or breathing trouble.',
    caseNo: '1003',
    pin: '3456',
    approved: true,
    day: 3,
    tenure: 20,
    phases: [
      {
        id: 'aman-p1',
        name: 'Symptom relief',
        lengthDays: 7,
        checks: ['Fever check', 'Sore throat', 'Hydration'],
      },
      {
        id: 'aman-p2',
        name: 'Recovery',
        lengthDays: 13,
        checks: ['Energy check', 'Finish medicines'],
      },
    ],
    checkInFrequency: 'Daily',
    status: 'On track',
    remarks: 'Hostel-friendly care: keep warm water in a flask, rest between classes, steam twice daily.',
    tips: [
      'Keep a flask of warm water in your hostel room',
      'Do warm saltwater gargles and steam twice daily',
      'Rest between classes and avoid cold drinks',
    ],
    medicines: [
      {
        id: 'aman-m1',
        name: 'Cetirizine 10 mg',
        purpose: 'Relieves runny nose and sneezing',
        dose: '1 tablet',
        dosesPerDay: 1,
        timings: ['08:00 PM'],
        startDay: 1,
        endDay: 10,
        takenSlots: [],
      },
    ],
    labTests: [],
    dangerSigns: [
      {
        id: 'aman-d1',
        symptom: 'Difficulty breathing or persistent high fever',
        keywords: ['difficulty breathing', 'shortness of breath', 'high fever', 'breathless', 'सांस लेने में तकलीफ'],
        emergencyInstruction: 'Visit the campus clinic or nearest emergency hospital right away.',
      },
    ],
    alerts: [],
    summaries: [],
    appointment: '2026-12-05',
  },
]

export const SEEDED_ESCALATIONS: EscalationItem[] = [
  {
    id: 'esc-sunita-1',
    patientId: 'sunita',
    question: 'Is mild swelling in my feet normal?',
    status: 'open',
    createdAt: 'Yesterday · 4:30 PM',
  },
]

export function createEmptyConsultationDraft(): ConsultationDraft {
  const card = CARE_PLAN_PRESETS.cardiac
  return {
    patientMode: 'new',
    existingPatientId: 'ravi',
    name: '',
    age: '32',
    phone: '',
    language: 'en',
    caregiverName: '',
    caregiverPhone: '',
    guardianName: '',
    guardianPhone: '',
    diagnosis: '',
    severity: 'Moderate',
    precautions: '',
    dangerSigns: [
      {
        id: 'ds-init-1',
        symptom: 'Chest pain',
        keywords: ['chest pain', 'सीने में दर्द'],
        emergencyInstruction: 'Call 108 or go to the nearest hospital now.',
      },
    ],
    medicines: [
      {
        id: 'med-init-1',
        name: 'Aspirin 75 mg',
        purpose: 'Keeps blood flowing smoothly',
        dose: '1 tablet (75 mg)',
        dosesPerDay: 1,
        timings: ['08:00 AM'],
        startDay: 1,
        endDay: 60,
        takenSlots: [],
      },
    ],
    labTests: [
      {
        id: 'lab-init-1',
        name: 'Blood pressure reading',
        instructions: 'Measure once daily in the morning',
        dueDay: 14,
        completed: false,
      },
    ],
    remarks: '',
    appointment: '',
    carePlanPreset: 'cardiac',
    tenureDays: card.tenureDays,
    checkInFrequency: card.frequency,
    phases: card.phases.map((p) => ({ ...p, checks: [...p.checks] })),
  }
}
