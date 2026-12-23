"""
Checks an answer against what was actually retrieved, with plain rules.

* A citation number that points at nothing is removed.
* A sentence stating a medicine amount that appears in none of the retrieved
  text is removed: a made-up dose is the most dangerous thing a model can add.
"""

import re

_CITATION = re.compile(r"\s?[\[【](\d{1,2})(?:†[^\]】]*)?[\]】]")
_DOSE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|g|ml|iu|units?|tablets?|capsules?|pills?|drops?|puffs?|teaspoons?)\b",
    re.I,
)
_SENTENCE = re.compile(r"(?<=[.!?।])\s+|\n")

SAFE_DOSE_LINE = "For the right amount, follow the medicine label or ask a pharmacist or doctor."


def _squash(text: str) -> str:
    return re.sub(r"[\s,]+", "", text.lower())


def check(answer: str, sources: list, evidence: list):
    """Returns (checked_answer, cited_sources, notes)."""
    notes = []
    known = _squash(" ".join(evidence))

    removed = False
    lines = []
    for line in answer.split("\n"):
        kept = []
        for sentence in re.split(r"(?<=[.!?।])\s+", line):
            if any(_squash(m) not in known for m in _DOSE.findall(sentence)):
                removed = True
                continue
            kept.append(sentence)
        lines.append(" ".join(kept))
    answer = "\n".join(lines).strip()

    if removed:
        answer = f"{answer}\n\n{SAFE_DOSE_LINE}".strip()
        notes.append("Removed a medicine amount that was not in any trusted source")

    # Keep only real citations and renumber them 1, 2, 3 in order of use.
    order = []

    def renumber(match):
        number = int(match.group(1))
        if not 1 <= number <= len(sources):
            return ""
        if number not in order:
            order.append(number)
        return f" [{order.index(number) + 1}]"

    answer = _CITATION.sub(renumber, answer)
    cited = [sources[n - 1] for n in order]

    return answer.strip(), cited, notes
