'use client'

import { useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  AudioLines,
  CalendarDays,
  Check,
  CheckCircle2,
  ClipboardList,
  ListChecks,
  Mic,
  Plus,
  ShieldCheck,
  Sparkles,
  UserRound,
  X,
} from 'lucide-react'
import { useVoiceCapture } from '@/hooks/useVoiceCapture'
import { extractConsultationFromTranscript } from '@/lib/agent/patientAgent'
import {
  buildTimingsForDoseCount,
  CARE_PLAN_PRESETS,
  createEmptyConsultationDraft,
  suggestTipsForCondition,
} from '@/lib/data/seed'
import type {
  ConsultationDraft,
  DangerSign,
  LabTest,
  Medicine,
  PatientCase,
  Phase,
  Severity,
} from '@/types/care'

interface NewConsultationViewProps {
  patients: PatientCase[]
  onBack: () => void
  onApproveCase: (created: PatientCase) => void
}

export function NewConsultationView({ patients, onBack, onApproveCase }: NewConsultationViewProps) {
  const [consent, setConsent] = useState(false)
  const [transcript, setTranscript] = useState('')
  const [draft, setDraft] = useState<ConsultationDraft>(createEmptyConsultationDraft)
  const [approvedInfo, setApprovedInfo] = useState<{ caseNo: string; pin: string; name: string } | null>(null)
  const [approvalError, setApprovalError] = useState<string | null>(null)

  const voice = useVoiceCapture('en')
  const remarksVoice = useVoiceCapture('en')
  const approveVoice = useVoiceCapture('en')

  const isMinor = Number(draft.age) > 0 && Number(draft.age) < 18

  const missingFields: string[] = []
  if (draft.patientMode === 'new' && !draft.name.trim()) missingFields.push('Patient name missing')
  if (isMinor && (!draft.guardianName.trim() || !draft.guardianPhone.trim())) {
    missingFields.push('Guardian details required under 18')
  }
  if (!draft.diagnosis.trim()) missingFields.push('No diagnosis given')
  if (draft.dangerSigns.filter((d) => d.symptom.trim() && d.emergencyInstruction.trim()).length === 0) {
    missingFields.push('No danger signs given')
  }
  if (draft.medicines.filter((m) => m.name.trim()).length === 0) {
    missingFields.push('No medicines specified')
  }
  if (!draft.appointment) missingFields.push('Missing next appointment date')

  const handleToggleListening = async () => {
    if (!consent) return
    if (voice.isListening) {
      const res = await voice.stop()
      const combined = (res.text || voice.liveText).trim()
      if (combined) {
        setTranscript((prev) => (prev ? `${prev} ${combined}` : combined))
      }
    } else {
      await voice.start()
    }
  }

  const handleExtractToForm = async () => {
    let latestTranscript = transcript
    if (voice.isListening) {
      const res = await voice.stop()
      const spoken = (res.text || voice.liveText).trim()
      if (spoken) {
        latestTranscript = latestTranscript ? `${latestTranscript} ${spoken}` : spoken
        setTranscript(latestTranscript)
      }
    }

    const extracted = extractConsultationFromTranscript(latestTranscript, draft)
    setDraft((prev) => {
      const presetKey = extracted.carePlanPreset ?? prev.carePlanPreset
      const preset = CARE_PLAN_PRESETS[presetKey]
      return {
        ...prev,
        ...extracted,
        phases:
          extracted.carePlanPreset && extracted.carePlanPreset !== prev.carePlanPreset
            ? preset.phases.map((p) => ({ ...p, checks: [...p.checks] }))
            : prev.phases,
        checkInFrequency:
          extracted.carePlanPreset && extracted.carePlanPreset !== prev.carePlanPreset
            ? preset.frequency
            : prev.checkInFrequency,
      }
    })
  }

  const handleSelectPreset = (key: 'acute' | 'cardiac' | 'pregnancy' | 'custom') => {
    const preset = CARE_PLAN_PRESETS[key]
    setDraft((prev) => ({
      ...prev,
      carePlanPreset: key,
      tenureDays: preset.tenureDays,
      checkInFrequency: preset.frequency,
      phases: preset.phases.map((p) => ({ ...p, checks: [...p.checks] })),
    }))
  }

  const updateMedicine = (index: number, patch: Partial<Medicine>) => {
    setDraft((prev) => ({
      ...prev,
      medicines: prev.medicines.map((m, i) => (i === index ? { ...m, ...patch } : m)),
    }))
  }

  const updateDangerSign = (index: number, patch: Partial<DangerSign>) => {
    setDraft((prev) => ({
      ...prev,
      dangerSigns: prev.dangerSigns.map((d, i) => (i === index ? { ...d, ...patch } : d)),
    }))
  }

  const updatePhase = (index: number, patch: Partial<Phase>) => {
    setDraft((prev) => ({
      ...prev,
      phases: prev.phases.map((p, i) => (i === index ? { ...p, ...patch } : p)),
    }))
  }

  const updateLabTest = (index: number, patch: Partial<LabTest>) => {
    setDraft((prev) => ({
      ...prev,
      labTests: prev.labTests.map((l, i) => (i === index ? { ...l, ...patch } : l)),
    }))
  }

  const handleApprove = () => {
    setApprovalError(null)
    if (!consent) {
      setApprovalError('Confirm patient consent before approving this case.')
      return
    }
    if (missingFields.length > 0) {
      setApprovalError(`Please complete required fields before approval: ${missingFields.join(' · ')}`)
      return
    }

    const existing = patients.find((p) => p.id === draft.existingPatientId)
    const nextCaseNo = String(Math.max(1000, ...patients.map((p) => Number(p.caseNo) || 1000)) + 1)
    const generatedPin = String(Math.floor(1000 + Math.random() * 9000))

    const resolvedName = draft.patientMode === 'existing' && existing ? existing.name : draft.name.trim()
    const resolvedAge = draft.patientMode === 'existing' && existing ? existing.age : Number(draft.age) || 32
    const resolvedTips = draft.remarks
      .split(/\n|•/)
      .map((line) => line.trim())
      .filter(Boolean)

    const newCase: PatientCase = {
      id: `case-${nextCaseNo}`,
      name: resolvedName,
      age: resolvedAge,
      phone: draft.phone || existing?.phone || '+91 98000 00000',
      language: draft.language,
      condition: draft.diagnosis.trim(),
      severity: draft.severity,
      precautions: draft.precautions.trim() || 'Follow your doctor instructions.',
      caseNo: nextCaseNo,
      pin: generatedPin,
      approved: true,
      day: 1,
      tenure: Math.max(1, draft.tenureDays),
      phases: draft.phases.map((p) => ({ ...p, checks: [...p.checks] })),
      checkInFrequency: draft.checkInFrequency,
      status: 'On track',
      caregiverName: draft.caregiverName.trim() || existing?.caregiverName,
      caregiverPhone: draft.caregiverPhone.trim() || existing?.caregiverPhone,
      guardianName: isMinor ? draft.guardianName.trim() : undefined,
      guardianPhone: isMinor ? draft.guardianPhone.trim() : undefined,
      remarks: draft.remarks.trim(),
      tips: resolvedTips.length > 0 ? resolvedTips : suggestTipsForCondition(draft.diagnosis, resolvedAge),
      medicines: draft.medicines
        .filter((m) => m.name.trim())
        .map((m) => ({ ...m, timings: [...m.timings], takenSlots: [] })),
      labTests: draft.labTests.filter((l) => l.name.trim()).map((l) => ({ ...l })),
      dangerSigns: draft.dangerSigns
        .filter((d) => d.symptom.trim())
        .map((d) => ({
          ...d,
          keywords: d.keywords.length > 0 ? d.keywords : [d.symptom.toLowerCase()],
        })),
      alerts: [],
      summaries: [],
      appointment: draft.appointment,
    }

    onApproveCase(newCase)
    setApprovedInfo({ caseNo: nextCaseNo, pin: generatedPin, name: resolvedName })
  }

  const handleVoiceApprove = async () => {
    if (approveVoice.isListening) {
      const res = await approveVoice.stop()
      const spoken = (res.text || approveVoice.liveText).toLowerCase()
      if (spoken.includes('approve') || spoken.includes('confirm')) {
        handleApprove()
      } else {
        setApprovalError('Say "approve" to finalize and publish this care plan.')
      }
    } else {
      await approveVoice.start()
    }
  }

  const handleRemarksDictate = async () => {
    if (remarksVoice.isListening) {
      const res = await remarksVoice.stop()
      const spoken = (res.text || remarksVoice.liveText).trim()
      if (spoken) {
        setDraft((prev) => ({ ...prev, remarks: prev.remarks ? `${prev.remarks} ${spoken}` : spoken }))
      }
    } else {
      await remarksVoice.start()
    }
  }

  const suggestedChips = suggestTipsForCondition(draft.diagnosis || 'Heart', Number(draft.age))

  return (
    <div className="workspace-content consult-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            CARE WORKSPACE <span>/</span> NEW CONSULTATION
          </div>
          <h1>Consultation studio</h1>
          <p>Capture the visit once by voice, verify missing fields, and approve to share with the patient.</p>
        </div>
        <button className="button button-outline" onClick={onBack}>
          <ArrowLeft size={15} /> Back to patients
        </button>
      </div>

      {approvedInfo && (
        <div className="approval-card">
          <span className="approval-icon">
            <Check size={21} />
          </span>
          <div>
            <b>Case #{approvedInfo.caseNo} approved for {approvedInfo.name}</b>
            <p>This care plan is now active and accessible in the Patient App and Voice Call Mode.</p>
          </div>
          <div className="approval-pin">
            PIN <b>{approvedInfo.pin}</b>
          </div>
          <button className="icon-btn" onClick={() => setApprovedInfo(null)} aria-label="Dismiss confirmation">
            <X size={16} />
          </button>
        </div>
      )}

      <div className="consult-grid">
        <div className="consult-left">
          <section className="surface-card consent-card">
            <SectionHeader icon={ShieldCheck} title="1. Patient consent" />
            <p className="small-copy">Confirm patient permission before recording or creating a care plan.</p>
            <label className="consent-check">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <span>I confirm the patient has given consent to voice recording and follow-up care.</span>
            </label>
            <button
              className={`button ${consent ? 'button-outline' : 'button-primary'}`}
              onClick={() => setConsent(true)}
              disabled={consent}
            >
              <Mic size={15} />
              {consent ? 'Consent confirmed' : 'Confirm consent by voice'}
            </button>
          </section>

          <section className="surface-card">
            <SectionHeader icon={UserRound} title="2. Patient details" />
            <div className="segmented">
              <button
                type="button"
                className={draft.patientMode === 'new' ? 'active' : ''}
                onClick={() => setDraft((prev) => ({ ...prev, patientMode: 'new' }))}
              >
                New patient
              </button>
              <button
                type="button"
                className={draft.patientMode === 'existing' ? 'active' : ''}
                onClick={() => {
                  const selected = patients.find((p) => p.id === draft.existingPatientId) ?? patients[0]
                  setDraft((prev) => ({
                    ...prev,
                    patientMode: 'existing',
                    name: selected.name,
                    age: String(selected.age),
                    phone: selected.phone,
                    language: selected.language,
                  }))
                }}
              >
                Existing patient
              </button>
            </div>

            {draft.patientMode === 'existing' && (
              <label className="field-label">
                Select patient
                <select
                  value={draft.existingPatientId}
                  onChange={(e) => {
                    const selected = patients.find((p) => p.id === e.target.value)
                    setDraft((prev) => ({
                      ...prev,
                      existingPatientId: e.target.value,
                      name: selected?.name ?? prev.name,
                      age: selected ? String(selected.age) : prev.age,
                      phone: selected?.phone ?? prev.phone,
                      language: selected?.language ?? prev.language,
                    }))
                  }}
                >
                  {patients.map((p) => (
                    <option value={p.id} key={p.id}>
                      {p.name} · #{p.caseNo}
                    </option>
                  ))}
                </select>
              </label>
            )}

            <div className="field-grid">
              <label className="field-label">
                Full name
                <input
                  value={draft.name}
                  onChange={(e) => setDraft((prev) => ({ ...prev, name: e.target.value }))}
                  placeholder="Patient's full name"
                />
              </label>
              <label className="field-label">
                Age
                <input
                  type="number"
                  min="0"
                  value={draft.age}
                  onChange={(e) => setDraft((prev) => ({ ...prev, age: e.target.value }))}
                />
              </label>
              <label className="field-label">
                Phone number
                <input
                  type="tel"
                  value={draft.phone}
                  onChange={(e) => setDraft((prev) => ({ ...prev, phone: e.target.value }))}
                  placeholder="+91 98765 43210"
                />
              </label>
              <label className="field-label">
                Preferred language
                <select
                  value={draft.language}
                  onChange={(e) => setDraft((prev) => ({ ...prev, language: e.target.value as 'en' | 'hi' }))}
                >
                  <option value="en">English</option>
                  <option value="hi">Hindi</option>
                </select>
              </label>
              <label className="field-label">
                Caregiver name <span className="optional">Optional</span>
                <input
                  value={draft.caregiverName}
                  onChange={(e) => setDraft((prev) => ({ ...prev, caregiverName: e.target.value }))}
                  placeholder="Family caregiver"
                />
              </label>
              <label className="field-label">
                Caregiver phone <span className="optional">Optional</span>
                <input
                  type="tel"
                  value={draft.caregiverPhone}
                  onChange={(e) => setDraft((prev) => ({ ...prev, caregiverPhone: e.target.value }))}
                  placeholder="+91 98765 43210"
                />
              </label>
            </div>

            {isMinor && (
              <div className="guardian-box">
                <strong>
                  <ShieldCheck size={16} /> Guardian details <span>REQUIRED UNDER 18</span>
                </strong>
                <div className="field-grid">
                  <label className="field-label">
                    Guardian full name
                    <input
                      value={draft.guardianName}
                      onChange={(e) => setDraft((prev) => ({ ...prev, guardianName: e.target.value }))}
                      placeholder="Parent or guardian"
                    />
                  </label>
                  <label className="field-label">
                    Guardian phone
                    <input
                      type="tel"
                      value={draft.guardianPhone}
                      onChange={(e) => setDraft((prev) => ({ ...prev, guardianPhone: e.target.value }))}
                      placeholder="Guardian's number"
                    />
                  </label>
                </div>
              </div>
            )}
          </section>

          <section className="surface-card recorder-card">
            <SectionHeader icon={AudioLines} title="3. Voice capture (Wispr Flow)" />
            <p className="small-copy">Explain the condition, prescription, and danger signs aloud.</p>
            <button
              type="button"
              disabled={!consent}
              className={`listen-button ${voice.isListening ? 'is-listening' : ''}`}
              onClick={handleToggleListening}
            >
              <span className="listen-orb">
                <Mic size={21} />
              </span>
              <span>
                <b>{voice.isListening ? 'Listening… Tap to stop' : 'Start listening'}</b>
                <small>{consent ? 'Uses Wispr Flow 16kHz WAV or browser speech' : 'Confirm consent above to enable'}</small>
              </span>
              {voice.isListening && (
                <span className="waveform">
                  <i />
                  <i />
                  <i />
                  <i />
                  <i />
                </span>
              )}
            </button>

            <div className="transcript-label">
              <span>LIVE TRANSCRIPT</span>
              <span className={voice.isListening ? 'recording-indicator' : ''}>
                {voice.isListening ? 'RECORDING' : voice.status === 'Idle' ? 'READY' : voice.status.toUpperCase()}
              </span>
            </div>
            <textarea
              className="transcript-box"
              value={voice.isListening && voice.liveText ? `${transcript} ${voice.liveText}`.trim() : transcript}
              onChange={(e) => setTranscript(e.target.value)}
              placeholder="Live speech transcript will appear here (or type notes)…"
            />
            {voice.error && <p className="inline-error">{voice.error}</p>}

            <div className="recorder-actions">
              <button
                type="button"
                className="button button-outline"
                onClick={() =>
                  setTranscript(
                    'Patient has mild heart strain. Take Aspirin 75 mg once every morning to keep blood flowing smoothly. Limit salt and take a 15-minute morning walk. If you have chest pain, call 108 immediately. Follow up on December 12.',
                  )
                }
              >
                <AudioLines size={15} /> Simulate sample
              </button>
              <button type="button" className="button button-primary" disabled={!consent} onClick={handleExtractToForm}>
                <Check size={15} /> Stop & auto-fill form
              </button>
            </div>
          </section>
        </div>

        <div className="consult-right">
          {missingFields.length > 0 && (
            <div className="missing-strip">
              <AlertCircle size={17} />
              <div>
                <b>Highlighted missing fields</b>
                <span>{missingFields.join(' · ')}</span>
              </div>
            </div>
          )}

          <section className="surface-card">
            <SectionHeader icon={ClipboardList} title="Condition description & danger signs" />
            <div className="field-grid">
              <label className="field-label">
                Diagnosis
                <input
                  value={draft.diagnosis}
                  onChange={(e) => setDraft((prev) => ({ ...prev, diagnosis: e.target.value }))}
                  placeholder="e.g. Heart care follow-up"
                />
              </label>
              <label className="field-label">
                Severity
                <select
                  value={draft.severity}
                  onChange={(e) => setDraft((prev) => ({ ...prev, severity: e.target.value as Severity }))}
                >
                  <option value="Mild">Mild</option>
                  <option value="Moderate">Moderate</option>
                  <option value="Severe">Severe</option>
                </select>
              </label>
            </div>
            <label className="field-label">
              Precautions
              <textarea
                value={draft.precautions}
                onChange={(e) => setDraft((prev) => ({ ...prev, precautions: e.target.value }))}
                placeholder="Simple, specific precautions for the patient…"
                rows={2}
              />
            </label>

            <div className="field-label">
              Danger signs <span className="optional">Each needs an emergency instruction</span>
            </div>
            {draft.dangerSigns.map((sign, index) => (
              <div className="danger-row" key={sign.id}>
                <input
                  aria-label="Danger sign symptom"
                  value={sign.symptom}
                  onChange={(e) =>
                    updateDangerSign(index, {
                      symptom: e.target.value,
                      keywords: [e.target.value.toLowerCase()],
                    })
                  }
                  placeholder="Symptom (e.g. Chest pain)"
                />
                <input
                  aria-label="Emergency instruction"
                  value={sign.emergencyInstruction}
                  onChange={(e) => updateDangerSign(index, { emergencyInstruction: e.target.value })}
                  placeholder="Emergency instruction (e.g. Call 108 now)"
                />
                <button
                  type="button"
                  className="icon-btn"
                  aria-label="Remove danger sign"
                  onClick={() =>
                    setDraft((prev) => ({
                      ...prev,
                      dangerSigns: prev.dangerSigns.filter((_, i) => i !== index),
                    }))
                  }
                >
                  <X size={15} />
                </button>
              </div>
            ))}
            <button
              type="button"
              className="text-action"
              onClick={() =>
                setDraft((prev) => ({
                  ...prev,
                  dangerSigns: [
                    ...prev.dangerSigns,
                    { id: `ds-${Date.now()}`, symptom: '', keywords: [], emergencyInstruction: '' },
                  ],
                }))
              }
            >
              <Plus size={14} /> Add danger sign
            </button>
          </section>

          <section className="surface-card">
            <SectionHeader icon={Activity} title="Prescription & number of doses" />
            <div className="medicine-editor">
              {draft.medicines.map((med, index) => (
                <div className="medicine-edit-card" key={med.id}>
                  <div className="medicine-edit-heading">
                    <b>MEDICINE {String(index + 1).padStart(2, '0')}</b>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label="Remove medicine"
                      onClick={() =>
                        setDraft((prev) => ({
                          ...prev,
                          medicines: prev.medicines.filter((_, i) => i !== index),
                        }))
                      }
                    >
                      <X size={15} />
                    </button>
                  </div>
                  <div className="field-grid">
                    <label className="field-label">
                      Medicine name
                      <input
                        value={med.name}
                        onChange={(e) => updateMedicine(index, { name: e.target.value })}
                        placeholder="e.g. Aspirin 75 mg"
                      />
                    </label>
                    <label className="field-label">
                      Dose strength
                      <input
                        value={med.dose}
                        onChange={(e) => updateMedicine(index, { dose: e.target.value })}
                        placeholder="e.g. 1 tablet"
                      />
                    </label>
                  </div>

                  <div className="dose-row">
                    <label className="field-label">
                      Number of doses / day
                      <select
                        value={med.dosesPerDay}
                        onChange={(e) => {
                          const count = Number(e.target.value)
                          updateMedicine(index, {
                            dosesPerDay: count,
                            timings: buildTimingsForDoseCount(count),
                          })
                        }}
                      >
                        {[1, 2, 3, 4].map((n) => (
                          <option key={n} value={n}>
                            {n} {n === 1 ? 'dose / day' : 'doses / day'}
                          </option>
                        ))}
                      </select>
                    </label>
                    <div className="dose-timing">
                      <small>TIMING SLOTS</small>
                      <div>
                        {med.timings.map((slot) => (
                          <span key={slot}>{slot}</span>
                        ))}
                      </div>
                    </div>
                  </div>

                  <div className="field-grid">
                    <label className="field-label">
                      Simple-word purpose
                      <input
                        value={med.purpose}
                        onChange={(e) => updateMedicine(index, { purpose: e.target.value })}
                        placeholder="Why the patient takes this"
                      />
                    </label>
                    <div className="field-grid">
                      <label className="field-label">
                        Start day
                        <input
                          type="number"
                          min="1"
                          value={med.startDay}
                          onChange={(e) => updateMedicine(index, { startDay: Number(e.target.value) || 1 })}
                        />
                      </label>
                      <label className="field-label">
                        End day
                        <input
                          type="number"
                          min="1"
                          value={med.endDay}
                          onChange={(e) => updateMedicine(index, { endDay: Number(e.target.value) || 1 })}
                        />
                      </label>
                    </div>
                  </div>
                </div>
              ))}
              <button
                type="button"
                className="text-action"
                onClick={() =>
                  setDraft((prev) => ({
                    ...prev,
                    medicines: [
                      ...prev.medicines,
                      {
                        id: `med-${Date.now()}`,
                        name: '',
                        purpose: '',
                        dose: '1 tablet',
                        dosesPerDay: 1,
                        timings: ['08:00 AM'],
                        startDay: 1,
                        endDay: prev.tenureDays,
                        takenSlots: [],
                      },
                    ],
                  }))
                }
              >
                <Plus size={14} /> Add medicine
              </button>
            </div>
          </section>

          <section className="surface-card">
            <SectionHeader icon={Sparkles} title="Remarks & condition suggestions" />
            <div className="textarea-with-action">
              <textarea
                value={draft.remarks}
                onChange={(e) => setDraft((prev) => ({ ...prev, remarks: e.target.value }))}
                placeholder="Personalized advice & lifestyle suggestions for this patient's condition…"
                rows={3}
              />
              <button
                type="button"
                className={`icon-btn ${remarksVoice.isListening ? 'text-red-600' : ''}`}
                title="Dictate remarks by voice"
                onClick={handleRemarksDictate}
              >
                <Mic size={16} />
              </button>
            </div>
            <button
              type="button"
              className="button button-outline suggest-button"
              onClick={() =>
                setDraft((prev) => ({
                  ...prev,
                  remarks: suggestedChips.map((tip) => `• ${tip}`).join('\n'),
                }))
              }
            >
              <Sparkles size={15} /> Suggest tips for condition
            </button>
            <div className="tip-chips">
              {suggestedChips.map((chip) => (
                <button
                  type="button"
                  key={chip}
                  onClick={() =>
                    setDraft((prev) => ({
                      ...prev,
                      remarks: prev.remarks ? `${prev.remarks}\n• ${chip}` : `• ${chip}`,
                    }))
                  }
                >
                  + {chip}
                </button>
              ))}
            </div>
          </section>

          <section className="surface-card">
            <SectionHeader icon={ListChecks} title="Lab tests" />
            {draft.labTests.map((lab, index) => (
              <div className="danger-row" key={lab.id}>
                <input
                  value={lab.name}
                  onChange={(e) => updateLabTest(index, { name: e.target.value })}
                  placeholder="Test name"
                />
                <input
                  value={lab.instructions}
                  onChange={(e) => updateLabTest(index, { instructions: e.target.value })}
                  placeholder="Instructions & timing"
                />
                <button
                  type="button"
                  className="icon-btn"
                  aria-label="Remove lab test"
                  onClick={() =>
                    setDraft((prev) => ({ ...prev, labTests: prev.labTests.filter((_, i) => i !== index) }))
                  }
                >
                  <X size={15} />
                </button>
              </div>
            ))}
            <button
              type="button"
              className="text-action"
              onClick={() =>
                setDraft((prev) => ({
                  ...prev,
                  labTests: [
                    ...prev.labTests,
                    { id: `lab-${Date.now()}`, name: '', instructions: '', dueDay: 14, completed: false },
                  ],
                }))
              }
            >
              <Plus size={14} /> Add lab test
            </button>
          </section>

          <section className="surface-card">
            <SectionHeader icon={CalendarDays} title="Next appointment & care plan" />
            <label className="field-label">
              Next appointment date
              <input
                type="date"
                value={draft.appointment}
                onChange={(e) => setDraft((prev) => ({ ...prev, appointment: e.target.value }))}
              />
            </label>

            {draft.patientMode === 'new' && (
              <div className="care-plan-builder">
                <div className="care-plan-title">
                  <span>
                    <Activity size={16} />
                  </span>
                  <div>
                    <b>New-patient care plan</b>
                    <small>Pick a condition preset (e.g., 6–12 months cardiac vs 20–30 days cold) or customize.</small>
                  </div>
                </div>
                <div className="preset-grid">
                  {(Object.keys(CARE_PLAN_PRESETS) as Array<'acute' | 'cardiac' | 'pregnancy' | 'custom'>).map((key) => {
                    const p = CARE_PLAN_PRESETS[key]
                    return (
                      <button
                        type="button"
                        key={key}
                        className={draft.carePlanPreset === key ? 'chosen' : ''}
                        onClick={() => handleSelectPreset(key)}
                      >
                        <strong>{p.label}</strong>
                        <small>{p.subtitle}</small>
                      </button>
                    )
                  })}
                </div>
                <div className="field-grid">
                  <label className="field-label">
                    Tenure (days)
                    <input
                      type="number"
                      min="1"
                      value={draft.tenureDays}
                      onChange={(e) => setDraft((prev) => ({ ...prev, tenureDays: Number(e.target.value) || 1 }))}
                    />
                  </label>
                  <label className="field-label">
                    Check-in frequency
                    <select
                      value={draft.checkInFrequency}
                      onChange={(e) =>
                        setDraft((prev) => ({
                          ...prev,
                          checkInFrequency: e.target.value as 'Daily' | 'Twice Weekly' | 'Weekly',
                        }))
                      }
                    >
                      <option value="Daily">Daily</option>
                      <option value="Twice Weekly">Twice Weekly</option>
                      <option value="Weekly">Weekly</option>
                    </select>
                  </label>
                </div>

                {draft.phases.map((phase, index) => (
                  <div className="phase-edit" key={phase.id}>
                    <span className="phase-index">{String(index + 1).padStart(2, '0')}</span>
                    <input
                      value={phase.name}
                      onChange={(e) => updatePhase(index, { name: e.target.value })}
                      aria-label="Phase name"
                      placeholder="Phase name"
                    />
                    <input
                      type="number"
                      min="1"
                      value={phase.lengthDays}
                      onChange={(e) => updatePhase(index, { lengthDays: Number(e.target.value) || 1 })}
                      aria-label="Phase length in days"
                    />
                    <input
                      value={phase.checks.join(', ')}
                      onChange={(e) =>
                        updatePhase(index, {
                          checks: e.target.value
                            .split(',')
                            .map((s) => s.trim())
                            .filter(Boolean),
                        })
                      }
                      aria-label="Phase checks"
                      placeholder="Checks"
                    />
                  </div>
                ))}
                <button
                  type="button"
                  className="text-action"
                  onClick={() =>
                    setDraft((prev) => ({
                      ...prev,
                      phases: [
                        ...prev.phases,
                        { id: `phase-${Date.now()}`, name: `Phase ${prev.phases.length + 1}`, lengthDays: 30, checks: ['Symptom check'] },
                      ],
                    }))
                  }
                >
                  <Plus size={14} /> Add phase
                </button>
              </div>
            )}
          </section>

          {approvalError && <div className="inline-error-box">{approvalError}</div>}

          <footer className="approval-footer">
            <p>
              <ShieldCheck size={15} /> Not visible to patient until approved
            </p>
            <button type="button" className="button button-outline" onClick={handleVoiceApprove}>
              <Mic size={15} /> {approveVoice.isListening ? 'Listening for "Approve"…' : 'Say “Approve”'}
            </button>
            <button type="button" className="button button-primary" onClick={handleApprove}>
              <CheckCircle2 size={16} /> Approve & generate case #
            </button>
          </footer>
        </div>
      </div>
    </div>
  )
}

function SectionHeader({ icon: Icon, title }: { icon: React.ElementType; title: string }) {
  return (
    <div className="section-title">
      <div className="section-title-left">
        <span className="section-icon">
          <Icon size={17} />
        </span>
        <h3>{title}</h3>
      </div>
    </div>
  )
}
