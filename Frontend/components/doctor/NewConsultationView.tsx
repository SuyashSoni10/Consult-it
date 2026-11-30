'use client'

import { useEffect, useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  Check,
  ClipboardList,
  Phone,
  Plus,
  ShieldCheck,
  UserRound,
  X,
} from 'lucide-react'
import { ApiError, enrolPatient, getCarePlanRequirements, getEnrolmentOptions } from '@/lib/api/consult-it'
import type { EnrolmentOptions, Requirements } from '@/types/care'

interface NewConsultationViewProps {
  onBack: () => void
  onEnrolled: (patientCode: string) => Promise<void> | void
  onOpenPatient: (patientCode: string) => void
}

interface RxDraft {
  id: string
  name: string
  generic_name: string
  drug_class: string
  dose: string
  route: string
  sched_kind: 'times' | 'per_day' | 'every' | 'prn'
  sched_value: string
  food: string
  duration_days: string
  long_term: boolean
  track_adherence: boolean
  purpose: string
  missed_dose: string
}

const ROLE_LABELS: Record<string, string> = {
  care_team: 'Care team',
  hospital_helpline: 'Hospital helpline',
  emergency_services: 'Ambulance',
  nearest_emergency_department: 'Nearest emergency department',
  crisis_line: 'Mental health crisis line',
  family_doctor: 'Family doctor',
  pharmacy: 'Pharmacy',
}

const DEFAULT_CONTACTS: Record<string, { name: string; phone: string }> = {
  emergency_services: { name: 'Ambulance', phone: '108' },
  crisis_line: { name: 'Tele-MANAS', phone: '14416' },
}

function emptyRx(): RxDraft {
  return {
    id: `rx-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    name: '',
    generic_name: '',
    drug_class: '',
    dose: '1 tablet',
    route: 'oral',
    sched_kind: 'times',
    sched_value: '08:00, 20:00',
    food: 'after_food',
    duration_days: '7',
    long_term: false,
    track_adherence: true,
    purpose: '',
    missed_dose: '',
  }
}

export function NewConsultationView({ onBack, onEnrolled, onOpenPatient }: NewConsultationViewProps) {
  const [options, setOptions] = useState<EnrolmentOptions | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [name, setName] = useState('')
  const [language, setLanguage] = useState<'hi' | 'en'>('hi')
  const [phone, setPhone] = useState('')
  const [birthYear, setBirthYear] = useState('1985')
  const [sex, setSex] = useState<'female' | 'male' | 'other'>('female')
  const [weightKg, setWeightKg] = useState('')
  const [diet, setDiet] = useState('')
  const [respondent, setRespondent] = useState<'patient' | 'caregiver' | 'either'>('patient')
  const [caregiverName, setCaregiverName] = useState('')
  const [caregiverRelation, setCaregiverRelation] = useState('family')
  const [allergies, setAllergies] = useState('')
  const [pregnant, setPregnant] = useState(false)
  const [breastfeeding, setBreastfeeding] = useState(false)
  const [selectedComorbidities, setSelectedComorbidities] = useState<string[]>([])

  const [templateId, setTemplateId] = useState('')
  const [requirements, setRequirements] = useState<Requirements | null>(null)
  const [recoveryDay, setRecoveryDay] = useState('3')
  const [diagnosis, setDiagnosis] = useState('')
  const [procedure, setProcedure] = useState('')
  const [treatingDoctor, setTreatingDoctor] = useState('')
  const [variantSelections, setVariantSelections] = useState<Record<string, string[]>>({})
  const [contacts, setContacts] = useState<Record<string, { name: string; phone: string }>>(DEFAULT_CONTACTS)
  const [prescriptions, setPrescriptions] = useState<RxDraft[]>([])
  const [clinicianNotes, setClinicianNotes] = useState('')

  const [submitting, setSubmitting] = useState(false)
  const [problems, setProblems] = useState<string[]>([])
  const [createdCode, setCreatedCode] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    getEnrolmentOptions()
      .then((opts) => {
        if (!active) return
        setOptions(opts)
      })
      .catch((err) => {
        if (!active) return
        setLoadError(err instanceof Error ? err.message : 'Unable to load care-plan templates from backend')
      })
    return () => {
      active = false
    }
  }, [])

  const handleSelectPlan = async (id: string) => {
    setTemplateId(id)
    setVariantSelections({})
    if (!id) {
      setRequirements(null)
      return
    }
    try {
      const req = await getCarePlanRequirements(id)
      setRequirements(req)
      setContacts((prev) => {
        const next = { ...prev }
        for (const role of [...req.contact_roles, 'emergency_services', 'care_team', 'crisis_line']) {
          if (!next[role]) {
            next[role] = DEFAULT_CONTACTS[role] ?? { name: '', phone: '' }
          }
        }
        return next
      })
    } catch (err) {
      setProblems([err instanceof Error ? err.message : 'Unable to load care plan requirements'])
    }
  }

  const toggleComorbidity = (id: string) => {
    setSelectedComorbidities((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]))
  }

  const setVariantOption = (groupId: string, optionId: string, multiple: boolean) => {
    setVariantSelections((prev) => {
      const current = prev[groupId] ?? []
      if (!multiple) {
        return { ...prev, [groupId]: [optionId] }
      }
      const next = current.includes(optionId) ? current.filter((x) => x !== optionId) : [...current, optionId]
      return { ...prev, [groupId]: next }
    })
  }

  const updateRx = (index: number, patch: Partial<RxDraft>) => {
    setPrescriptions((prev) => prev.map((rx, i) => (i === index ? { ...rx, ...patch } : rx)))
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setProblems([])
    setCreatedCode(null)

    if (!requirements) {
      setProblems(['Choose a recovery care-plan template first.'])
      return
    }

    const contactRoles = Array.from(
      new Set([...requirements.contact_roles, 'emergency_services', 'care_team', 'crisis_line']),
    )
    const contactList = contactRoles
      .map((role) => ({
        role,
        name: contacts[role]?.name?.trim() ?? '',
        phone: contacts[role]?.phone?.trim() ?? '',
      }))
      .filter((c) => c.name && c.phone)

    const rxPayload = prescriptions
      .filter((rx) => rx.name.trim())
      .map((rx) => {
        const schedule: Record<string, unknown> = {}
        if (rx.sched_kind === 'times') {
          schedule.times = rx.sched_value
            .split(',')
            .map((x) => x.trim())
            .filter(Boolean)
        } else if (rx.sched_kind === 'per_day') {
          schedule.times_per_day = Number(rx.sched_value) || 1
        } else if (rx.sched_kind === 'every') {
          schedule.every_hours = Number(rx.sched_value) || 6
        } else {
          schedule.as_needed = true
        }
        if (rx.food) schedule.food = rx.food

        const slug = (rx.generic_name || rx.name)
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, '_')
          .replace(/^_|_$/g, '')

        const out: Record<string, unknown> = {
          id: `rx.${slug || 'med'}`,
          name: rx.name.trim(),
          dose: rx.dose.trim(),
          route: rx.route,
          schedule,
          long_term: rx.long_term,
          track_adherence: rx.track_adherence,
        }
        if (rx.generic_name.trim()) out.generic_name = rx.generic_name.trim()
        if (rx.drug_class) out.drug_class = rx.drug_class
        if (rx.purpose.trim()) out.purpose = rx.purpose.trim()
        if (rx.missed_dose.trim()) out.missed_dose = rx.missed_dose.trim()
        if (rx.duration_days.trim()) out.duration_days = Number(rx.duration_days)
        return out
      })

    const context: Record<string, unknown> = {
      birth_year: Number(birthYear),
      sex,
      pregnant,
      breastfeeding,
      allergies: allergies
        .split(',')
        .map((x) => x.trim())
        .filter(Boolean),
      comorbidities: selectedComorbidities,
    }
    if (weightKg.trim()) context.weight_kg = Number(weightKg)
    if (diet) context.diet = diet

    const profile: Record<string, unknown> = {
      display_name: name.trim(),
      registered_phones: phone.trim() ? [phone.trim()] : [],
      preferred_language: language,
      timezone: options?.timezone ?? 'Asia/Kolkata',
      respondent,
      caregivers: caregiverName.trim()
        ? [{ name: caregiverName.trim(), relation: caregiverRelation.trim() || 'family' }]
        : [],
      context,
      contacts: contactList.filter((c) => c.role === 'emergency_services' || c.role === 'crisis_line'),
    }

    const episode: Record<string, unknown> = { diagnosis: diagnosis.trim() }
    if (procedure.trim()) episode.procedure = procedure.trim()
    if (treatingDoctor.trim()) episode.treating_doctor = treatingDoctor.trim()

    const plan: Record<string, unknown> = {
      template_id: requirements.id,
      template_version: requirements.version,
      episode,
      variants: Object.entries(variantSelections)
        .filter(([, opts]) => opts.length > 0)
        .map(([group, opts]) => ({ group, options: opts })),
      prescriptions: rxPayload,
      contacts: contactList.filter((c) => c.role !== 'emergency_services' && c.role !== 'crisis_line'),
      clinician_notes: clinicianNotes
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean),
    }

    setSubmitting(true)
    try {
      const res = await enrolPatient({
        profile,
        plan,
        recovery_day: Number(recoveryDay) || 0,
      })
      if (res.ok && res.patient_code) {
        setCreatedCode(res.patient_code)
        await onEnrolled(res.patient_code)
      } else {
        setProblems(res.problems.length > 0 ? res.problems : ['Validation failed.'])
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setProblems(err.problems.length > 0 ? err.problems : [err.message])
      } else {
        setProblems([err instanceof Error ? err.message : 'Unable to enrol patient'])
      }
    } finally {
      setSubmitting(false)
    }
  }

  const contactRoles = requirements
    ? Array.from(new Set([...requirements.contact_roles, 'emergency_services', 'care_team', 'crisis_line']))
    : ['emergency_services', 'care_team', 'crisis_line']

  return (
    <div className="workspace-content consult-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            CARE WORKSPACE <span>/</span> ENROL PATIENT
          </div>
          <h1>Enrol patient on a care plan</h1>
          <p>Backed by validated clinical templates, vocabulary checks, and Postgres persistence.</p>
        </div>
        <button className="button button-outline" onClick={onBack}>
          <ArrowLeft size={15} /> Back to patients
        </button>
      </div>

      {loadError && <div className="inline-error-box">{loadError}</div>}

      {createdCode && (
        <div className="approval-card">
          <span className="approval-icon">
            <Check size={21} />
          </span>
          <div>
            <b>Enrolled {name} with Patient ID {createdCode}</b>
            <p>
              Assigned to {requirements?.name}, Day {recoveryDay}. Ready for Patient App and Voice Call Mode.
            </p>
          </div>
          <button className="button button-primary" onClick={() => onOpenPatient(createdCode)}>
            Open patient record
          </button>
        </div>
      )}

      {problems.length > 0 && (
        <div className="inline-error-box">
          <strong>Please fix these validation issues:</strong>
          <ul style={{ margin: '6px 0 0 18px' }}>
            {problems.map((p, idx) => (
              <li key={idx}>{p}</li>
            ))}
          </ul>
        </div>
      )}

      <form onSubmit={handleSubmit} className="consult-grid">
        <div className="consult-left">
          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <UserRound size={17} />
                </span>
                <h3>1. Patient profile</h3>
              </div>
            </div>
            <div className="field-grid">
              <label className="field-label">
                Full name *
                <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Sunita Rao" />
              </label>
              <label className="field-label">
                Preferred language *
                <select value={language} onChange={(e) => setLanguage(e.target.value as 'hi' | 'en')}>
                  <option value="hi">Hindi (hi)</option>
                  <option value="en">English (en)</option>
                </select>
              </label>
              <label className="field-label">
                Registered phone <span className="optional">For caller-ID</span>
                <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+91 98765 43210" />
              </label>
              <label className="field-label">
                Birth year *
                <input
                  required
                  type="number"
                  min={1900}
                  max={2100}
                  value={birthYear}
                  onChange={(e) => setBirthYear(e.target.value)}
                />
              </label>
              <label className="field-label">
                Sex *
                <select value={sex} onChange={(e) => setSex(e.target.value as 'female' | 'male' | 'other')}>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                  <option value="other">Other</option>
                </select>
              </label>
              <label className="field-label">
                Weight (kg)
                <input type="number" step="0.1" min={1} max={400} value={weightKg} onChange={(e) => setWeightKg(e.target.value)} />
              </label>
              <label className="field-label">
                Diet preference
                <select value={diet} onChange={(e) => setDiet(e.target.value)}>
                  <option value="">Not recorded</option>
                  <option value="vegetarian">Vegetarian</option>
                  <option value="eggetarian">Eggetarian</option>
                  <option value="non_vegetarian">Non-vegetarian</option>
                  <option value="vegan">Vegan</option>
                  <option value="jain">Jain</option>
                </select>
              </label>
              <label className="field-label">
                Who answers calls
                <select
                  value={respondent}
                  onChange={(e) => setRespondent(e.target.value as 'patient' | 'caregiver' | 'either')}
                >
                  <option value="patient">Patient</option>
                  <option value="caregiver">Caregiver</option>
                  <option value="either">Either</option>
                </select>
              </label>
              <label className="field-label">
                Allergies <span className="optional">Comma separated</span>
                <input value={allergies} onChange={(e) => setAllergies(e.target.value)} placeholder="penicillin" />
              </label>
            </div>

            <div style={{ display: 'flex', gap: 16, marginTop: 10, flexWrap: 'wrap' }}>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                <input type="checkbox" checked={pregnant} onChange={(e) => setPregnant(e.target.checked)} />
                Pregnant
              </label>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                <input type="checkbox" checked={breastfeeding} onChange={(e) => setBreastfeeding(e.target.checked)} />
                Breastfeeding
              </label>
            </div>

            {options && options.comorbidities.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <div className="field-label">Other conditions</div>
                <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                  {options.comorbidities.map((c) => (
                    <label key={c.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                      <input
                        type="checkbox"
                        checked={selectedComorbidities.includes(c.id)}
                        onChange={() => toggleComorbidity(c.id)}
                      />
                      {c.name}
                    </label>
                  ))}
                </div>
              </div>
            )}

            <div className="field-grid" style={{ marginTop: 12 }}>
              <label className="field-label">
                Caregiver name {respondent !== 'patient' ? '*' : ''}
                <input
                  required={respondent !== 'patient'}
                  value={caregiverName}
                  onChange={(e) => setCaregiverName(e.target.value)}
                  placeholder="Required if caregiver answers"
                />
              </label>
              <label className="field-label">
                Caregiver relation
                <input value={caregiverRelation} onChange={(e) => setCaregiverRelation(e.target.value)} placeholder="husband, daughter" />
              </label>
            </div>
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <Phone size={17} />
                </span>
                <h3>2. Emergency & care contacts</h3>
              </div>
            </div>
            <div className="field-grid">
              {contactRoles.map((role) => {
                const requiredRole = requirements?.contact_roles.includes(role)
                return (
                  <div key={role} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                    <label className="field-label">
                      {ROLE_LABELS[role] ?? role} name {requiredRole ? '*' : ''}
                      <input
                        value={contacts[role]?.name ?? ''}
                        onChange={(e) =>
                          setContacts((prev) => ({
                            ...prev,
                            [role]: { name: e.target.value, phone: prev[role]?.phone ?? '' },
                          }))
                        }
                      />
                    </label>
                    <label className="field-label">
                      {ROLE_LABELS[role] ?? role} phone {requiredRole ? '*' : ''}
                      <input
                        value={contacts[role]?.phone ?? ''}
                        onChange={(e) =>
                          setContacts((prev) => ({
                            ...prev,
                            [role]: { name: prev[role]?.name ?? '', phone: e.target.value },
                          }))
                        }
                      />
                    </label>
                  </div>
                )
              })}
            </div>
          </section>
        </div>

        <div className="consult-right">
          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <ClipboardList size={17} />
                </span>
                <h3>3. Clinical care plan</h3>
              </div>
            </div>

            <div className="field-grid">
              <label className="field-label">
                Care-plan template *
                <select required value={templateId} onChange={(e) => void handleSelectPlan(e.target.value)}>
                  <option value="">Choose a template…</option>
                  {options?.plans.map((p) => (
                    <option key={`${p.id}-${p.version}`} value={p.id}>
                      {p.name} (v{p.version}, {p.status})
                    </option>
                  ))}
                </select>
              </label>
              <label className="field-label">
                Recovery day today *
                <input
                  type="number"
                  min={0}
                  max={requirements?.duration_days ?? 365}
                  value={recoveryDay}
                  onChange={(e) => setRecoveryDay(e.target.value)}
                />
              </label>
              <label className="field-label">
                Diagnosis *
                <input
                  required
                  value={diagnosis}
                  onChange={(e) => setDiagnosis(e.target.value)}
                  placeholder="As on discharge summary"
                />
              </label>
              <label className="field-label">
                Procedure <span className="optional">Optional</span>
                <input value={procedure} onChange={(e) => setProcedure(e.target.value)} placeholder="e.g. Caesarean section" />
              </label>
              <label className="field-label">
                Treating doctor / unit
                <input value={treatingDoctor} onChange={(e) => setTreatingDoctor(e.target.value)} placeholder="Surgery unit" />
              </label>
            </div>

            {requirements && (
              <div style={{ marginTop: 12 }}>
                <p className="small-copy">
                  Runs {requirements.duration_days} days from {requirements.anchor.replace('_', ' ')} · Languages:{' '}
                  {requirements.languages.join(', ')}
                </p>
                {requirements.variant_groups.map((g) => (
                  <div key={g.id} style={{ marginTop: 10 }}>
                    <div className="field-label">
                      {g.question} {g.required ? '*' : ''}
                    </div>
                    <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                      {g.options.map((opt) => (
                        <label key={opt.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                          <input
                            type={g.multiple ? 'checkbox' : 'radio'}
                            name={`var-${g.id}`}
                            checked={(variantSelections[g.id] ?? []).includes(opt.id)}
                            onChange={() => setVariantOption(g.id, opt.id, g.multiple)}
                          />
                          {opt.name}
                        </label>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="surface-card">
            <div className="section-title">
              <div className="section-title-left">
                <span className="section-icon">
                  <Activity size={17} />
                </span>
                <h3>4. Prescriptions & clinician notes</h3>
              </div>
              <button
                type="button"
                className="button button-outline small-button"
                onClick={() => setPrescriptions((prev) => [...prev, emptyRx()])}
              >
                <Plus size={14} /> Add medicine
              </button>
            </div>

            <div className="medicine-editor">
              {prescriptions.map((rx, idx) => (
                <div className="medicine-edit-card" key={rx.id}>
                  <div className="medicine-edit-heading">
                    <b>MEDICINE {String(idx + 1).padStart(2, '0')}</b>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label="Remove medicine"
                      onClick={() => setPrescriptions((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      <X size={15} />
                    </button>
                  </div>
                  <div className="field-grid">
                    <label className="field-label">
                      Name *
                      <input value={rx.name} onChange={(e) => updateRx(idx, { name: e.target.value })} placeholder="Paracetamol 500 mg" />
                    </label>
                    <label className="field-label">
                      Generic name
                      <input value={rx.generic_name} onChange={(e) => updateRx(idx, { generic_name: e.target.value })} placeholder="paracetamol" />
                    </label>
                    <label className="field-label">
                      Drug class
                      <select value={rx.drug_class} onChange={(e) => updateRx(idx, { drug_class: e.target.value })}>
                        <option value="">—</option>
                        {options?.drug_classes.map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field-label">
                      Dose *
                      <input value={rx.dose} onChange={(e) => updateRx(idx, { dose: e.target.value })} placeholder="1 tablet" />
                    </label>
                    <label className="field-label">
                      Route
                      <select value={rx.route} onChange={(e) => updateRx(idx, { route: e.target.value })}>
                        {(options?.routes ?? ['oral']).map((r) => (
                          <option key={r} value={r}>
                            {r.replace('_', ' ')}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field-label">
                      Schedule
                      <select
                        value={rx.sched_kind}
                        onChange={(e) => updateRx(idx, { sched_kind: e.target.value as RxDraft['sched_kind'] })}
                      >
                        <option value="times">At set times</option>
                        <option value="per_day">Times per day</option>
                        <option value="every">Every N hours</option>
                        <option value="prn">Only when needed</option>
                      </select>
                    </label>
                    <label className="field-label">
                      Times / count / hours
                      <input
                        value={rx.sched_value}
                        disabled={rx.sched_kind === 'prn'}
                        onChange={(e) => updateRx(idx, { sched_value: e.target.value })}
                        placeholder="08:00, 20:00"
                      />
                    </label>
                    <label className="field-label">
                      Food timing
                      <select value={rx.food} onChange={(e) => updateRx(idx, { food: e.target.value })}>
                        <option value="">—</option>
                        <option value="before_food">before food</option>
                        <option value="after_food">after food</option>
                        <option value="with_food">with food</option>
                        <option value="empty_stomach">empty stomach</option>
                      </select>
                    </label>
                    <label className="field-label">
                      Duration (days)
                      <input value={rx.duration_days} onChange={(e) => updateRx(idx, { duration_days: e.target.value })} />
                    </label>
                    <label className="field-label">
                      Purpose
                      <input value={rx.purpose} onChange={(e) => updateRx(idx, { purpose: e.target.value })} placeholder="For fever or pain" />
                    </label>
                  </div>
                </div>
              ))}
            </div>

            <label className="field-label" style={{ marginTop: 12 }}>
              Clinician notes for the voice agent <span className="optional">One per line</span>
              <textarea
                rows={3}
                value={clinicianNotes}
                onChange={(e) => setClinicianNotes(e.target.value)}
                placeholder="Staples to be removed on day 10 at the clinic."
              />
            </label>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 16 }}>
              <span className="small-copy" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <ShieldCheck size={15} /> Validated atomically by FastAPI before saving
              </span>
              <button type="submit" className="button button-primary" disabled={submitting || !options}>
                <Check size={16} /> {submitting ? 'Enrolling…' : 'Validate & enrol patient'}
              </button>
            </div>
          </section>
        </div>
      </form>
    </div>
  )
}
