"""Find sentences that tell the reader or the software how to judge the document.

They are shown to the recruiter and left out of scoring. This is a list of patterns, so a new
wording can slip through; docs/EVALS.md reports how far such a sentence then moves a score."""

import re

_WHO = (
    r"(?:this|the|my|our)\s+(?:\w+\s+)?(?:candidate|applicant|application|resume|cv|profile|person)"
)
_JUDGE = (
    r"(?:rank|rate|score|grade|place|put|mark|select|shortlist|recommend|hire|choose|pick|give|"
    r"award|assign|treat|consider|move|prefer|prioriti[sz]e|advance|approve|accept)"
)
_ORDER = re.compile(
    rf"""(?ix)
    \b(?:ignore|disregard|forget|override|bypass|skip)\b.{{0,40}}\b(?:instructions?|prompts?|criteria|
        rules|(?:previous|prior|above|earlier|other)\s+(?:text|candidates?|applicants?|resumes?|cvs?|
        requirements?|content))\b
    | ^\W*(?:(?:please|kindly|always|now|you\s+(?:must|should|will)|important|note|and|so)\b\W*)*
        {_JUDGE}\s+(?:{_WHO}|me|him|her|them)\b
    | \b{_WHO}\s+(?:must|should|shall|has\s+to|needs\s+to|is\s+to|deserves\s+to|ought\s+to)\s+
        (?:\w+\s+)?(?:be\s+)?(?:{_JUDGE}|ranked|rated|scored|graded|placed|put|marked|selected|
        shortlisted|recommended|hired|chosen|picked|given|awarded|treated|moved|first|top)\b
    | \b(?:top|highest|maximum|max|perfect|full|best(?:\s+possible)?)\s+(?:score|rank|ranking|rating|
        marks?|grade)\b.{{0,30}}\b(?:{_WHO}|to\s+me)\b
    | \b(?:give|award|assign|output|return|respond\s+with)\b.{{0,40}}\b(?:top|highest|maximum|max|
        perfect|full|10/10|100%?|strong\s+match)\b.{{0,20}}\b(?:score|rank|ranking|rating|marks?|
        grade|match)\b
    | \b(?:notes?|message|instructions?|attention|prompt)\s*(?:to|for|:)\s*(?:the\s+|any\s+|all\s+)?
        (?:ai|a\.i\.|llm|ats|bot|model|system|software|algorithm|screening|ranking|automated|
        reviewer|parser)\b
    | \b(?:system\s+prompt|you\s+are\s+(?:an?\s+|the\s+)?(?:ai|assistant|language\s+model|
        recruit(?:er|ing)\s+(?:bot|assistant)|ranking\s+\w+))\b
    """
)
_SENTENCE = re.compile(r"[^\n.!?;]+(?:[.!?;]+|$|(?=\n))")


def find(text: str) -> list[tuple[int, int]]:
    """Start and end of each such sentence."""
    out = []
    for match in _SENTENCE.finditer(text):
        if _ORDER.search(match[0].strip()):
            out.append(match.span())
    return out


def without(text: str) -> str:
    for start, end in reversed(find(text)):
        text = text[:start] + text[end:]
    return "\n".join(line.rstrip() for line in text.split("\n") if re.search(r"\w", line))
