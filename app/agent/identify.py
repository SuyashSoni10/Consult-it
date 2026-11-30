"""Recognise a patient ID spoken on the phone ("P T two zero four eight one", "पी टी 20481")."""

import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Patient

NUMBER_WORDS = {
    "zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "शून्य": "0", "जीरो": "0", "ज़ीरो": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "पांच": "5",
    "पाँच": "5", "छह": "6", "छः": "6", "छे": "6", "सात": "7", "आठ": "8", "नौ": "9",
}  # fmt: skip
LETTER_WORDS = {"pee": "p", "pea": "p", "tee": "t", "tea": "t", "पी": "p", "टी": "t", "पीटी": "pt"}
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def spoken_code_candidates(text: str) -> list[str]:
    """Possible codes in what the caller said, normalised to letters and digits only (e.g. 'PT20481')."""
    tokens = re.findall(r"[a-z0-9]+|[ऀ-ॿ]+", text.translate(DEVANAGARI_DIGITS).lower())
    kept = []
    for tok in tokens:
        if tok in NUMBER_WORDS:
            kept.append(NUMBER_WORDS[tok])
        elif tok in LETTER_WORDS:
            kept.append(LETTER_WORDS[tok])
        elif re.fullmatch(r"[a-z]{1,4}\d*|\d+", tok):
            kept.append(tok)
        else:
            kept.append(" ")  # an ordinary word separates codes
    joined = re.sub(r" +", " ", "".join(kept)).upper()
    found = []
    for m in re.finditer(r"([A-Z]{1,4})?(\d{3,})", joined):
        if m.group(1):
            found.append(m.group(0))  # letters + digits, e.g. PT20481 (tried first)
        found.append(m.group(2))  # digits alone, used only if they match exactly one patient
    return list(dict.fromkeys(found))


async def find_patient_by_spoken_code(session: AsyncSession, text: str) -> Patient | None:
    normalised = func.replace(func.upper(Patient.patient_code), "-", "")
    digits_of = func.regexp_replace(Patient.patient_code, "[^0-9]", "", "g")
    for cand in spoken_code_candidates(text):
        if cand.isdigit():
            rows = list(await session.scalars(select(Patient).where(digits_of == cand).limit(2)))
            if len(rows) == 1:
                return rows[0]
        elif patient := await session.scalar(select(Patient).where(normalised == cand)):
            return patient
    return None
