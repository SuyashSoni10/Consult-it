from app.agent.safety import GENERIC_EN, GENERIC_HI, mentions_symptom, speakable

TERMS = sorted(set(GENERIC_EN.split()) | set(GENERIC_HI.split()))


def test_mentions_symptom():
    for text in ["I have chest pain", "mujhe bukhar hai", "मुझे बुखार है", "the wound is leaking", "I fell in the bathroom"]:
        assert mentions_symptom(text, TERMS), text
    for text in ["when can I drive?", "what should I eat for lunch", "I am bored", "thank you, bye",
                 "I forgot my blood thinner this morning", "can I take a painkiller?"]:
        assert not mentions_symptom(text, TERMS), text


def test_speakable_strips_reasoning_markdown_and_symbols():
    raw = "<think>fever question</think>**Rest.**\n\n1. Drink 2 L/day\n2. If temp ≥ 38.5°C → call [knee.rf.wound_pain]"
    assert speakable(raw) == "Rest. Drink 2 L a day If temp at least 38.5 degrees, then call"
    assert speakable("<think>unterminated reasoning") == ""
    assert speakable("Any redness? (मैं आपके उत्तर को रिकॉर्ड करूँगा।)") == "Any redness?"
