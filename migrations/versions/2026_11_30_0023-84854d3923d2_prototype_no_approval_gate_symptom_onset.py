"""Prototype: no approval gate, symptom onset.

The prototype runs on draft care plans, so patients may be enrolled on any plan version.
Approved plans stay immutable (that trigger is kept), and transcripts stay append-only.

`check_in_answers.onset_at` records when the patient says a symptom started, which the
rule engine needs for `sustained_hours` criteria ("chest pain for more than 15 minutes").

Revision ID: 84854d3923d2
Revises: 840f17a6f5a6
Create Date: 2026-11-30 00:23:02.311059
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "84854d3923d2"
down_revision: str | Sequence[str] | None = "840f17a6f5a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RESTORE_APPROVAL_GATE = """
CREATE FUNCTION require_approved_template() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE plan_status text;
BEGIN
    SELECT status INTO plan_status FROM care_plan_templates
     WHERE id = NEW.template_id AND version = NEW.template_version;
    IF plan_status IS DISTINCT FROM 'approved' THEN
        RAISE EXCEPTION 'care plan % v% is %, not approved; patients can only be enrolled on approved plans',
            NEW.template_id, NEW.template_version, coalesce(plan_status, 'missing');
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER patient_care_plans_approved_template
    BEFORE INSERT OR UPDATE OF template_id, template_version ON patient_care_plans
    FOR EACH ROW EXECUTE FUNCTION require_approved_template();
"""


def upgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS patient_care_plans_approved_template ON patient_care_plans")
    op.execute("DROP FUNCTION IF EXISTS require_approved_template()")
    op.add_column("check_in_answers", sa.Column("onset_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "onset_before_recorded", "check_in_answers", "onset_at IS NULL OR onset_at <= recorded_at"
    )


def downgrade() -> None:
    op.drop_constraint("ck_check_in_answers_onset_before_recorded", "check_in_answers", type_="check")
    op.drop_column("check_in_answers", "onset_at")
    op.execute(RESTORE_APPROVAL_GATE)
