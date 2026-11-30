"""Code-level safety nets around the model: they work the same whichever model runs the agent.

- `speakable` cleans a model reply for text-to-speech (reasoning tags, markdown, symbols).
- `mentions_symptom` spots when the caller talks about a symptom, so the agent can be sent back
  to record it if the model answered without calling `record_observations`.
"""

import re

from app.care_plans.vocabulary import ClinicalVocabulary
from app.db.repositories import ActiveEpisode

# Word starts: "swell" matches "swollen"? No, so list both. Matched at word boundaries.
GENERIC_EN = """
pain painful hurt hurts hurting ache aching sore fever feverish temperature thermometer chill chills shiver
hot cold sweat sweating bleed bleeding blood clot swell swelling swollen breath breathless breathing
cough coughing phlegm vomit vomiting sick nausea nauseous dizzy dizziness faint fainted collapse
rash itch itchy pus wound stitch stitches staple incision dressing discharge leak leaking ooze oozing smell
chest headache diarrhoea diarrhea loose motion constipated constipation urine urinate pee stool stools
weak weakness numb numbness tingling tired tiredness exhausted fatigue sleep weight pulse heartbeat
palpitation pressure sugar red redness burning cramp calf leg fall fell fallen confused confusion drowsy
seizure fit unconscious vision blurred jaundice yellow appetite eating drinking thirsty dehydrated
low mood sad depressed anxious worried crying hopeless suicide
dard bukhar khoon sujan ulti chakkar kamzori saans khansi pet jalan thakan neend
"""
GENERIC_HI = """
दर्द बुखार ताप तापमान खून सूजन सांस साँस खांसी खाँसी उल्टी चक्कर बेहोश कमज़ोरी कमजोरी घाव टांके टाँके मवाद
पेशाब दस्त कब्ज जलन सुन्न थकान नींद वजन वज़न धड़कन दौरा सिरदर्द पेट पसीना ठंड कंपकंपी खुजली चोट गिर
"""
_ASCII = re.compile(r"^[a-z0-9 '-]+$")
# Phrases that contain a symptom word but are not symptoms ("my blood thinner", "a blood test").
NOT_SYMPTOMS = re.compile(
    r"blood[ -]?thinn\w*|blood tests?|blood reports?|pain ?killers?|pain relief|pain medicines?|"
    r"fever medicines?|खून पतला करने की दवा|दर्द की दवा",
    re.IGNORECASE,
)


def build_symptom_terms(episodes: list[ActiveEpisode], vocab: ClinicalVocabulary) -> list[str]:
    """Generic symptom words plus every lay phrase and lay term the patient's plans use."""
    terms = set(GENERIC_EN.split()) | set(GENERIC_HI.split())
    params = vocab.parameters_by_id
    for ep in episodes:
        for rule in ep.template.symptom_rules:
            terms |= {p.lower() for ph in rule.lay_phrases for p in ph.phrases}
            for q in rule.clarifying_questions:
                if q.parameter and q.parameter in params:
                    terms |= {t.lower() for t in params[q.parameter].lay_terms}
    return sorted(t for t in terms if len(t) >= 3)


def mentions_symptom(text: str, terms: list[str]) -> bool:
    lowered = NOT_SYMPTOMS.sub(" ", text.lower())
    for term in terms:
        if _ASCII.match(term):
            if re.search(rf"\b{re.escape(term)}\b", lowered):
                return True
        elif term in lowered:  # Devanagari and other scripts: no reliable \b
            return True
    return False


_THINK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL | re.IGNORECASE)
_REPLACE = [
    ("°C", " degrees"), ("°F", " degrees Fahrenheit"), ("°", " degrees"), ("≥", " at least "), ("≤", " at most "),
    ("%", " percent"), ("&", " and "), ("→", ", then "), ("±", " about "), ("×", " times "),
    ("/day", " a day"), ("/d", " a day"), ("/hour", " an hour"), ("/h", " an hour"), ("/min", " a minute"),
    ("/week", " a week"), ("24/7", "day and night"), ("/", " or "),
]


def speakable(text: str) -> str:
    """A model reply made safe for text-to-speech: no reasoning, markdown, lists or symbols."""
    text = _THINK.sub("", text)
    text = re.sub(r"[\u00a0\u2007\u202f\u2009]", " ", text)  # unusual spaces that TTS may read oddly
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # markdown links
    text = re.sub(r"\[[a-z0-9_.-]+\]", "", text)  # plan ids like [knee.rf.dvt]
    # asides about the system: "(I will record your answer)", "(मैं इसे रिकॉर्ड करूँगा)"
    text = re.sub(r"\([^)]*(record|note|log|tool|system|रिकॉर्ड|नोट)[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", text, flags=re.MULTILINE)  # list markers
    for old, new in _REPLACE:
        text = text.replace(old, new)
    text = re.sub(r"[*_#`>|~\\]+", "", text)
    text = re.sub(r"\s*\n+\s*", " ", text)
    text = re.sub(r"\s+([,.?!])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()
