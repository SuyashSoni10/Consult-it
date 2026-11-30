"""Demo patients for trying the agent: `uv run python -m app.db.demo`.

Dates are set relative to today, so each patient is always at the same point in recovery.
Run it again at any time to move the dates forward. Calls and readings are kept.
All names and phone numbers are made up.
"""

import argparse
import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select

from app.care_plans.patient_plan import PatientCarePlan, PatientProfile
from app.care_plans.validation import check_patient_plan

from .config import get_settings
from .models import Patient, PatientCarePlanRecord, PatientPhone
from .repositories import (
    enrol_patient,
    get_or_create_hospital,
    get_template,
    load_vocabulary,
    normalise_phone,
    start_episode,
)
from .session import get_engine, get_session_factory

AMBULANCE = {"role": "emergency_services", "name": "Ambulance", "phone": "108", "available": "24x7"}
CRISIS = {"role": "crisis_line", "name": "Tele-MANAS", "phone": "14416", "available": "24x7"}


def _team(dept: str, n: int) -> list[dict[str, Any]]:
    return [
        {"role": "care_team", "name": f"{dept} care team", "phone": f"+91 00000 01{n:03d}", "available": "24x7"},
        {"role": "hospital_helpline", "name": "Hospital helpline", "phone": "+91 00000 01000", "available": "24x7"},
        {"role": "nearest_emergency_department", "name": "Hospital emergency department", "phone": "+91 00000 01999"},
    ]


def demo_patients(now: datetime) -> list[tuple[dict, dict]]:
    def at(days_ago: float) -> str:
        return (now - timedelta(days=days_ago)).isoformat()

    def day(days_ago: float) -> str:
        return (now - timedelta(days=days_ago)).date().isoformat()

    return [
        (
            {
                "patient_id": "PT-20481", "display_name": "Asha Verma", "registered_phones": ["+91 00000 10002"],
                "preferred_language": "hi", "timezone": "Asia/Kolkata", "respondent": "either",
                "caregivers": [{"name": "Rakesh Verma", "relation": "husband", "preferred_language": "hi"}],
                "context": {"birth_year": 1997, "sex": "female", "weight_kg": 64, "breastfeeding": True,
                            "allergies": ["penicillin"], "diet": "vegetarian"},
                "contacts": [AMBULANCE, CRISIS],
            },
            {
                "id": "pcp-pt-20481-cs", "patient_id": "PT-20481", "template_id": "caesarean-section", "template_version": 1,
                "episode": {"diagnosis": "Term pregnancy, failure to progress in labour",
                            "procedure": "Emergency caesarean section, skin closed with staples",
                            "treating_doctor": "Obstetrics unit"},
                "anchors": [{"event": "procedure", "at": at(6)}, {"event": "discharge", "at": at(3)}],
                "variants": [{"group": "cs.closure", "options": ["cs.closure.removable"]}],
                "prescriptions": [
                    {"id": "rx.paracetamol", "name": "Paracetamol 500 mg", "generic_name": "paracetamol", "drug_class": "paracetamol",
                     "purpose": "For pain from the wound.", "dose": "2 tablets (1 g)",
                     "schedule": {"every_hours": 6, "as_needed": True, "max_doses_per_day": 4, "food": "after_food"},
                     "start_date": day(3), "duration_days": 7, "track_adherence": False,
                     "missed_dose": "It is only for pain. Take it when needed, never more than 4 times in 24 hours."},
                    {"id": "rx.enoxaparin", "name": "Enoxaparin 40 mg injection", "generic_name": "enoxaparin", "drug_class": "anticoagulant",
                     "purpose": "Prevents blood clots in the legs and lungs after the operation.", "dose": "40 mg",
                     "route": "injection_subcutaneous", "schedule": {"times": ["18:00"]}, "start_date": day(6), "duration_days": 10,
                     "missed_dose": "Take it as soon as you remember the same day. If it is already the next day, skip it and call the care team. Never take two at once.",
                     "side_effects_to_report": ["Bleeding that won't stop, or large bruises", "Blood in urine or black stools"]},
                    {"id": "rx.iron", "name": "Ferrous sulphate 200 mg", "generic_name": "ferrous sulphate", "dose": "1 tablet",
                     "schedule": {"times_per_day": 1, "food": "after_food"}, "start_date": day(3), "duration_days": 90,
                     "purpose": "For low iron after blood loss.", "instructions": "It can make stools dark; that is normal."},
                ],
                "contacts": _team("Obstetrics", 1),
                "clinician_notes": ["Staples to be removed on day 7 to 10 at the clinic."],
            },
        ),
        (
            {
                "patient_id": "PT-30001", "display_name": "Rahul Singh", "registered_phones": ["+91 00000 10003"],
                "preferred_language": "hi", "timezone": "Asia/Kolkata",
                "context": {"birth_year": 1991, "sex": "male", "weight_kg": 72, "diet": "non_vegetarian"},
                "contacts": [AMBULANCE, CRISIS],
            },
            {
                "id": "pcp-pt-30001-dengue", "patient_id": "PT-30001", "template_id": "dengue", "template_version": 1,
                "episode": {"diagnosis": "Dengue fever without warning signs (NS1 positive)", "treating_doctor": "General medicine OPD"},
                "anchors": [{"event": "symptom_onset", "at": at(4)}, {"event": "diagnosis", "at": at(2)}],
                "prescriptions": [
                    {"id": "rx.paracetamol", "name": "Paracetamol 650 mg", "generic_name": "paracetamol", "drug_class": "paracetamol",
                     "purpose": "For fever and body ache.", "dose": "1 tablet",
                     "schedule": {"every_hours": 6, "as_needed": True, "max_doses_per_day": 4}, "start_date": day(2), "duration_days": 7,
                     "track_adherence": False},
                ],
                "contacts": _team("Medicine", 2),
                "clinician_notes": ["Platelet count 1,32,000 on diagnosis. Repeat CBC on day 5 of fever."],
            },
        ),
        (
            {
                "patient_id": "PT-30002", "display_name": "Meera Iyer", "registered_phones": ["+91 00000 10004"],
                "preferred_language": "en", "timezone": "Asia/Kolkata",
                "context": {"birth_year": 1959, "sex": "female", "weight_kg": 71, "comorbidities": ["hypertension", "diabetes"],
                            "diet": "vegetarian"},
                "contacts": [AMBULANCE, CRISIS, {"role": "family_doctor", "name": "Family doctor", "phone": "+91 00000 01200"}],
            },
            {
                "id": "pcp-pt-30002-knee", "patient_id": "PT-30002", "template_id": "knee-replacement", "template_version": 1,
                "episode": {"diagnosis": "Osteoarthritis of the right knee", "procedure": "Right total knee replacement",
                            "treating_doctor": "Orthopaedics unit"},
                "anchors": [{"event": "procedure", "at": at(9)}, {"event": "discharge", "at": at(6)}],
                "variants": [{"group": "knee.type", "options": ["knee.type.total"]}],
                "prescriptions": [
                    {"id": "rx.paracetamol", "name": "Paracetamol 500 mg", "generic_name": "paracetamol", "drug_class": "paracetamol",
                     "dose": "2 tablets (1 g)", "schedule": {"times": ["08:00", "14:00", "20:00"]}, "start_date": day(6),
                     "duration_days": 14, "purpose": "Regular pain relief so you can do your exercises."},
                    {"id": "rx.rivaroxaban", "name": "Rivaroxaban 10 mg", "generic_name": "rivaroxaban", "drug_class": "anticoagulant",
                     "dose": "1 tablet", "schedule": {"times": ["09:00"]}, "start_date": day(8), "duration_days": 14,
                     "purpose": "Prevents blood clots after the operation.",
                     "missed_dose": "Take it as soon as you remember the same day. Do not take two on the same day.",
                     "side_effects_to_report": ["Unusual bleeding or bruising", "Black or bloody stools"]},
                ],
                "contacts": _team("Orthopaedics", 3),
            },
        ),
        (
            {
                "patient_id": "PT-30003", "display_name": "Vikram Rao", "registered_phones": ["+91 00000 10005"],
                "preferred_language": "en", "timezone": "Asia/Kolkata", "respondent": "either",
                "caregivers": [{"name": "Lakshmi Rao", "relation": "wife"}],
                "context": {"birth_year": 1968, "sex": "male", "weight_kg": 82, "comorbidities": ["diabetes"]},
                "contacts": [AMBULANCE, CRISIS],
            },
            {
                "id": "pcp-pt-30003-mi", "patient_id": "PT-30003", "template_id": "heart-attack", "template_version": 1,
                "episode": {"diagnosis": "Anterior wall STEMI", "procedure": "Primary angioplasty with one stent (radial access)",
                            "treating_doctor": "Cardiology unit"},
                "anchors": [{"event": "admission", "at": at(9)}, {"event": "discharge", "at": at(5)}],
                "prescriptions": [
                    {"id": "rx.aspirin", "name": "Aspirin 75 mg", "generic_name": "aspirin", "drug_class": "antiplatelet",
                     "dose": "1 tablet", "schedule": {"times": ["09:00"], "food": "after_food"}, "long_term": True,
                     "purpose": "Keeps the stent open and prevents another heart attack."},
                    {"id": "rx.ticagrelor", "name": "Ticagrelor 90 mg", "generic_name": "ticagrelor", "drug_class": "antiplatelet",
                     "dose": "1 tablet", "schedule": {"times": ["09:00", "21:00"]}, "start_date": day(9), "duration_days": 365,
                     "purpose": "Keeps the stent open. Never stop it without the heart doctor."},
                    {"id": "rx.atorvastatin", "name": "Atorvastatin 80 mg", "generic_name": "atorvastatin", "drug_class": "statin",
                     "dose": "1 tablet", "schedule": {"times": ["21:00"]}, "long_term": True, "purpose": "Lowers cholesterol."},
                    {"id": "rx.metoprolol", "name": "Metoprolol 25 mg", "generic_name": "metoprolol", "drug_class": "beta_blocker",
                     "dose": "1 tablet", "schedule": {"times": ["09:00", "21:00"]}, "long_term": True, "purpose": "Protects the heart."},
                    {"id": "rx.gtn", "name": "GTN spray 400 micrograms", "generic_name": "glyceryl trinitrate", "drug_class": "nitrate",
                     "dose": "1 spray under the tongue", "route": "sublingual",
                     "schedule": {"as_needed": True}, "long_term": True, "track_adherence": False,
                     "instructions": "Sit down before using it. One spray under the tongue; if the pain is not better in 5 minutes, one more spray."},
                ],
                "contacts": _team("Cardiology", 4),
                "clinician_notes": ["Ejection fraction 45 percent. Cardiac rehab referral sent."],
            },
        ),
    ]


async def load_demo(dry_run: bool = False) -> None:
    s = get_settings()
    now = datetime.now(UTC)
    async with get_session_factory()() as session, session.begin():
        hospital = await get_or_create_hospital(session, s.hospital_name, s.hospital_timezone)
        vocab = await load_vocabulary(session)
        for profile_data, plan_data in demo_patients(now):
            profile = PatientProfile.model_validate(profile_data)
            plan = PatientCarePlan.model_validate(plan_data)
            template = await get_template(session, plan.template_id, plan.template_version)
            if problems := check_patient_plan(profile, plan, template, vocab):
                raise SystemExit(f"{profile.patient_id}: " + "; ".join(problems))
            patient = await session.scalar(select(Patient).where(Patient.patient_code == profile.patient_id))
            if patient is None:
                patient = await enrol_patient(session, hospital, profile)
                await start_episode(session, patient, plan)
                print(f"enrolled  {profile.patient_id}  {profile.display_name:12}  {template.condition.name}")
                continue
            patient.profile = profile.model_dump(mode="json")
            patient.display_name = profile.display_name
            await session.execute(delete(PatientPhone).where(PatientPhone.patient_id == patient.id))
            for phone in {normalise_phone(p) for p in profile.registered_phones}:
                session.add(PatientPhone(phone=phone, patient_id=patient.id))
            record = await session.get(PatientCarePlanRecord, plan.id)
            record.document = plan.model_dump(mode="json")
            record.started_at = plan.anchor_dates()[template.anchor]
            print(f"refreshed {profile.patient_id}  {profile.display_name:12}  {template.condition.name} (dates moved to today)")
        if dry_run:
            await session.rollback()
            print("dry run: nothing written")
    await get_engine().dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    asyncio.run(load_demo(parser.parse_args().dry_run))


if __name__ == "__main__":
    main()
