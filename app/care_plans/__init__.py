"""Care plan schema: the source of truth the recovery agent answers from.

- `vocabulary.ClinicalVocabulary`: shared parameters (temperature, pain score, ...) every plan uses
- `template.CarePlanTemplate`: one clinician-approved plan per condition or procedure
- `patient_plan.PatientCarePlan`: one patient's pinned plan, dates, prescriptions and overrides
- `validation`: cross-document checks; run `uv run python -m app.care_plans` to check `data/`
"""

from .patient_plan import PatientCarePlan
from .template import CarePlanTemplate
from .vocabulary import ClinicalVocabulary

__all__ = ["CarePlanTemplate", "ClinicalVocabulary", "PatientCarePlan"]
