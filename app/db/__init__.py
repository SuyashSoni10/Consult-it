"""Postgres (Neon) persistence: SQLAlchemy 2.0 models, async sessions, migrations and seeding.

Clinical documents (care plans, patient profiles) are stored whole as JSONB and always pass
through the Pydantic models in `app.care_plans` on the way in and out. Data that grows with
every call (transcripts, check-in answers, escalations) gets normal relational columns.
"""
