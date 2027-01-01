"""Blind mode: find and remove personal details, with rules only. No language model is needed.

If a model is available its idea of the name is added to what the rules find, never used
instead. When the rules are unsure they say so: `unsure` lists why, and the caller must have a
person check the text before it is used blind. Names that are also ordinary words (Grace, Ruby)
are removed where they read as a name, left where they read as a word, and reported.

What this cannot do is described in docs/EVALS.md: hints such as college names, hobbies and
graduation years stay in the text."""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace

from app.dates import POINT, RANGE
from app.sections import Section, heading_kind
from app.vocabulary import (
    COMMUNITIES,
    PLACES,
    POSTCODE,
    STREET,
    TECH_WORDS,
    WORD_NAMES,
    is_job_title,
    is_organisation,
    tokens,
)


@dataclass(frozen=True)
class Redaction:
    label: str
    start: int
    end: int


@dataclass(frozen=True)
class Result:
    spans: list[Redaction]
    unsure: list[str]


TOKEN = {
    "NAME": "[NAME]", "OTHER_NAME": "[PERSON]", "EMAIL": "[EMAIL]", "PHONE": "[PHONE]",
    "URL": "[LINK]", "ADDRESS": "[ADDRESS]", "DOB": "[DATE OF BIRTH]", "AGE": "[AGE]",
    "GENDER": "[GENDER]", "MARITAL": "[MARITAL STATUS]", "NATIONALITY": "[NATIONALITY]",
    "ID": "[ID NUMBER]",
}  # fmt: skip

# Job titles that name a gender. Both forms become the same word.
NEUTRAL = {
    "waiter": "server", "waitress": "server", "hostess": "host", "actress": "actor",
    "stewardess": "steward", "headmaster": "head teacher", "headmistress": "head teacher",
}  # fmt: skip

UNSURE = {
    "no_name": "No name was found, so it may still be in the text.",
    "word_name": "Part of the name is also an ordinary word, and some uses were left in.",
    "person_left": "Something that looks like a person's name was left in.",
    "digits_left": "A long number that may be a phone or identity number was left in.",
}

EMAIL = re.compile(
    r"[\w.+%-]+\s?@\s?[\w-]+(?:\.[\w-]+)+|[\w.+-]+\s*[\[(]\s*at\s*[\])]\s*[\w-]+(?:\s*[\[(]\s*dot\s*[\])]\s*\w+|\.\w+)+",
    re.I,
)
PHONE = re.compile(r"(?<![\w.])(?:\+|\(\+?|00)?\d(?:[\s().\-\u2013/]{0,3}\d){6,14}(?!\w)")
PHONE_LABEL = re.compile(
    r"(?<![A-Za-z])(?:ph(?:one)?|mob(?:ile)?|tel(?:ephone)?|cell|contact|whats\s?app|call|fax|m|t|p)"
    r"(?:\s*(?:no|number|#))?\.?\s*[:.\-]*\s*$", re.I,
)  # fmt: skip
LINK = re.compile(
    r"(?:https?://|www\.)[^\s|,;]+"
    r"|\b(?:[\w-]+\.)+[a-z]{2,10}/[^\s|,;]*[\w/]"
    r"|(?<![\w.@])@[A-Za-z_][\w.]{2,}",
    re.I,
)
BARE_DOMAIN = re.compile(
    r"(?<![\w@.])[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|in|io|dev|me|co|uk|ai|app|site|info|example|"
    r"design|blog|studio|tech|xyz|page|online|art|portfolio)\b(?!\.?\w)", re.I,
)  # fmt: skip

HANDLE_LABEL = re.compile(
    r"\b(?:skype|hackerrank|leetcode|kaggle|gitlab|facebook|fb|orcid|dribbble|tiktok|youtube|twitter|instagram|insta|telegram|github|linkedin|behance|medium|wechat|line\s+id|x)"
    r"(?:\s+(?:id|handle))?\s*[:\-\u2013]\s*(?=\S)", re.I,
)  # fmt: skip
ID_LABEL = re.compile(
    r"\b(?:passport|aadhaa?r|pan|ssn|nric|cnic|national\s+id(?:entity)?|driving\s+licen[cs]e|"
    r"voter\s+id|social\s+security|id\s+card)(?:\s+(?:card\s+)?(?:no|number|#))?\.?\s*[:\-\u2013]\s*", re.I,
)  # fmt: skip
_SEP = r"(?:\s*[:\-\u2013=]+\s*|[ ]{3,})"
DOB_LABEL = re.compile(
    r"\b(?:date\s+of\s+birth|d\.?\s?o\.?\s?b\b\.?|birth\s?da(?:te|y)|birth|year\s+of\s+birth|born(?:\s+on)?)",
    re.I,
)
_YEARS = r"(?:\s*(?:years?|yrs?)(?:\s+(?:old|\d+\s+months?))?)?"
AGE = re.compile(
    rf"\b(aged?(?:\s*(?:&|and|/)\s*[\w.]+)?\s*[:\-\u2013]?\s*\d{{2}}{_YEARS})\b"
    r"|\b(\d{2}[\s-]*(?:years?|yrs?)[\s-]*(?:old|of\s+age|young))\b", re.I,
)  # fmt: skip
SHORT_AGE = re.compile(r"(?<![\w.])(\d{2}\s*(?:years?|yrs?|y/?o)\.?)(?=\s*(?:$|[,;|/)\n]))", re.I)
GENDER = re.compile(
    r"(?<!\w)(?:(?:he|she|they)\s?/\s?(?:him|her|them)(?:\s?/\s?(?:his|hers|theirs))?"
    r"|s/o|d/o|w/o|h/o|himself|herself|bhai|behen|didi|sir|madam|ma['\u2019]am|males?|females?|transgender|non-?binary"
    r"|wom[ae]n['\u2019]?s?|men(?:['\u2019]?s)?|man['\u2019]s|lad(?:y|ies)|gentlem[ae]n|girls?['\u2019]?|boys?['\u2019]?"
    r"|(?:chair|sales|sports?|fore|spokes|crafts|business|police|camera|repair|trades|fire|post|hand|service|drafts|watch|line|delivery|door|weather)m[ae]n(?:ship)?"
    r"|(?:chair|sales|sports?|business|police|spokes)wom[ae]n"
    r"|wait(?:er|ress)|host(?:ess)|actress|stewardess|headm(?:aster|istress)|house(?:wife|husband)"
    r"|mothers?(?!\s+tongue)|fathers?|mother-in-law|daughters?|sons?|wife|husband|brothers?|sisterhood|brotherhood|sorority|fraternity"
    r"|motherhood|fatherhood|mum|mom|dad|widow(?:er)?|bride|groom)(?:['\u2019]s)?(?!\w)", re.I,
)  # fmt: skip
PRONOUN = re.compile(r"(?<![\w/.'\u2019-])(?:[Hh]e|[Ss]he|[Hh]im|[Hh]is|[Hh]ers?)(?![\w/]|\.\w)")
HONORIFIC = re.compile(
    r"(?<![\w.])(?:Mrs?|Ms|Mx|Miss|Smt|Shri|Sri|Sh|Kumari|Km|Sardar|Messrs|MR|MRS|MS|SMT|SHRI|KUMARI|MISS|"
    r"Se\u00f1or(?:a|ita)?|Sra|Herr|Frau|Mme|Mlle|Monsieur|Madame|Signora?|Encik|Puan|Cik|Bapak|Ibu|Pak|"
    r"Khun|Alhaji|Alhaja|Hajia|Mzee)\.?(?!\s+(?:Office|Excel|Word|Access|Project|Teams|PowerPoint|Outlook|SQL|Dynamics|Windows|Visio|Degree|in|from)\b)(?=\s+(?:[A-Z]|$))"
)
KIN_LABEL = re.compile(
    r"\b(father|mother|husband|wife|spouse|guardian|parent|brother|sister|partner|nominee|emergency\s+contact)"
    r"(?:['\u2019]?s)?(?:\s*/\s*\w+(?:['\u2019]s)?)?(?:\s+name)?(?:" + _SEP + r"|\s+(?=[A-Z][a-z]+\s+[A-Z]))", re.I,
)  # fmt: skip
NAME_LABEL = re.compile(
    r"(?:^|(?<=[\s.(|]))(?:(?:full|english|given|legal|preferred|candidate|applicant|first|last|middle|sur|my)\s?(?:['\u2019]s\s+)?name|name(?:\s+of\s+(?:the\s+)?"
    r"(?:candidate|applicant)|\s+as\s+per\s+\w+)?|signature(?:\s*/\s*\w+)?|signed|surname)(?:\s+in\s+full)?"
    + _SEP + r"|\bfull\s+name\s+(?=[A-Z])", re.I,
)  # fmt: skip
MARITAL_LABEL = re.compile(
    r"\b(?:marital(?:\s+status)?|(?:civil|family|relationship)\s+status|status|children|dependents|dependants)"
    + _SEP, re.I,
)  # fmt: skip
_CHILD = r"(?:children|child|kids?|sons?|daughters?|twins|boys?|girls?)"
_COUNT = r"(?:no|an?|one|two|three|four|five|six|\d)"
_KIDS = rf"{_COUNT}\s+(?:\w+\s+)?{_CHILD}(?:\s*(?:,|and|&)?\s*{_COUNT}\s+{_CHILD})?"
MARITAL = re.compile(
    rf"(?<!\w)(?:(?:(?:not|happily|newly|recently|never|un)[\s-]*)?married(?:[,.]?\s+(?:with\s+|and\s+)?{_KIDS})?"
    rf"|otherwise\s+single|by\s+marriage|divorced|divorcee|widowed|bachelor(?=\s*[,.\n|]|$)|spinster"
    rf"|engaged\s+to\s+be\s+married|in\s+a\s+(?:civil\s+)?partnership|single\s+(?:mother|father|parent)"
    rf"|(?:mother|father|parent|mum|mom|dad)\s+(?:of|to)\s+(?:{_KIDS}|{_COUNT}\b|{_CHILD}))(?!\w)", re.I,
)  # fmt: skip
KIDS = re.compile(rf"(?<!\w){_KIDS}(?!\w)", re.I)
ORIGIN_LABEL = re.compile(
    r"\b(?:nationality|citizen(?:ship)?|religion|faith|tribe|denomination|ethnic\s+(?:group|origin)|caste|sub-?caste|"
    r"category|community|ethnicity|race|domicile)(?:\s*[/&]\s*\w+)?" + _SEP, re.I,
)  # fmt: skip
ORIGIN = re.compile(
    r"(?<!\w)[A-Z][a-z]+(?:an|ese|ish|i|ic|ch)\s+(?:national|citizen|passport(?:\s+holder)?)(?!\w)"
)
ADDRESS_LABEL = re.compile(
    r"\b(?:(?:(?:permanent|current|present|postal|mailing|home|residential|correspondence|communication|local|native|office)\s+)*"
    r"(?:address|addr)(?:\s+for\s+\w+)?|residence|residing\s+at|lives?\s+in|living\s+in|based\s+in|hometown|home\s+town|"
    r"native\s+place|location|place|city|chamber|resident\s+of|home|now\s+in|remote\s+from|settled\s+in|residing\s+in)(?:\s*[:\-\u2013]+\s*|(?<=in)\s+|(?<=at)\s+|(?<=of)\s+|(?<=from)\s+)", re.I,
)  # fmt: skip
OTHER_PERSON = re.compile(
    r"\b(?:report(?:s|ed|ing)?\s+(?:directly\s+)?to|under\s+(?:the\s+)?(?:guidance|supervision|mentorship)\s+of|"
    r"referees?\s*:|(?<!\w)C\.A\.(?=\s+[A-Z])|supervis(?:ed|or)\s*(?:by|:)|mentored\s+by|managed\s+by|guide\s*:|advis[eo]r\s*:|manager\s*:|referred\s+by|"
    r"assist(?:ed|ant\s+to|ing)|worked\s+(?:with|under)|junior\s+to|reference\s*:|contact\s+person\s*:)\s+", re.I,
)  # fmt: skip
CALLED = re.compile(
    r"\b(?:calls?|called|call)\s+(?:me|him|her)\s+(?:Miss\s+|Mr\.?\s+|Ms\.?\s+)?|\b(?:known\s+as|goes\s+by|nicknamed)\s+|"
    r"\b(?:signed|friends(?:\s+and\s+\w+)?:|write\s+to\s+\w+\s+as(?:\s+Dr\.?)?)\s+(?=[A-Z])"
)
CITED = re.compile(
    r"(?<!\w)(?:(?:da|de|van|von|del|di|el|al)\s+)?[A-Z\u00c0-\u00de][\w'\u2019-]+(?:\s[A-Z\u00c0-\u00de][\w'\u2019-]+)?,\s(?:[A-Z]\.[\s-]?){1,4}"
)
AFTER_QUOTE = re.compile(r"[\"\u201d.]\s*[(\-\u2013\u2014]*\s*(?=[A-Z])")
TAUGHT = re.compile(
    r"\b(?:mentored|mentoring|trained|coached|supported|supporting|hired|supervised|supervising|succeeded|replaced|"
    r"alongside|deputised\s+for|deputy\s+to)\s+(?=[A-Z])"
)
TITLE = (
    r"(?:Dr|Prof|Professor|Adv|ADV|Advocate|Er|CA|C\.A|Capt|Captain|Col|Rev|Fr|Sr|Hon|Engr|Eng|Ing|Arq|"
    r"Lic|Ar|Hav|Sgt|Cpt|Lt|Maj)\.?(?:\s*\(Retd\.?\))?"
)
# One word of a person's name, and a run of them.
_PART = r"(?:[A-Z\u00c0-\u00de][^\W\d_]*(?:['\u2019-][^\W\d_]+)*\.?|(?:bin|binti|al|el|de|da|van|von|der|den|di|le|la|du|dos|bint|ibn|ul|ur|e)(?=\s))"
PERSON = re.compile(rf"(?:{TITLE}\s+)?{_PART}(?:\s+{_PART}){{0,4}}")
LABEL_LIKE = re.compile(r"^[\s\d.)]*[A-Za-z][\w\s./'\u2019()-]{1,34}?\s*[:\u2013-]\s*\S")
NOT_A_NAME = frozenset(
    [
        "curriculum",
        "vitae",
        "resume",
        "cv",
        "bio",
        "data",
        "biodata",
        "profile",
        "page",
        "confidential",
        "contact",
        "email",
        "phone",
        "mobile",
        "address",
        "the",
        "a",
        "an",
        "and",
        "of",
        "in",
        "for",
        "with",
        "at",
        "to",
        "i",
        "we",
        "my",
        "our",
        "sincerely",
        "yours",
        "faithfully",
        "regards",
        "thank",
        "you",
        "signature",
        "date",
        "place",
        "name",
        "gender",
        "sex",
        "nationality",
        "religion",
        "caste",
        "birth",
        "passport",
        "marital",
        "status",
        "signature",
        "experience",
        "updated",
        "version",
        "open",
        "available",
        "seeking",
        "hybrid",
        "remote",
        "team",
        "office",
        "based",
        "city",
        "state",
        "phd",
        "mba",
        "mca",
        "msc",
        "bsc",
        "btech",
        "mtech",
        "beng",
        "meng",
        "rn",
        "pmp",
        "cfa",
        "acca",
        "fcca",
        "cpa",
        "esq",
        "jr",
        "sr",
        "ii",
        "iii",
    ]
)


class _Document:
    def __init__(self, text: str, sections: list[Section]) -> None:
        self.text = text
        self.sections = sections
        self.spans: list[Redaction] = []
        self.unsure: list[str] = []
        self.named: list[str] = []  # values of a "Name" row

    def add(self, label: str, start: int, end: int) -> None:
        while start < end and self.text[start] in " \t\n,;:|(-\u2013":
            start += 1
        while end > start and self.text[end - 1] in " \t\n,;:|-\u2013":
            end -= 1
        if end > start:
            self.spans.append(Redaction(label, start, end))

    def taken(self, start: int, end: int) -> bool:
        return any(s.start < end and start < s.end for s in self.spans)

    def kind_at(self, offset: int) -> str:
        for section in self.sections:
            if section.start <= offset < section.end:
                return section.kind
        return "other"

    def personal(self, offset: int) -> bool:
        return self.kind_at(offset) in ("header", "personal", "declaration")

    def lines(self) -> Iterator[tuple[int, str]]:
        offset = 0
        for line in self.text.split("\n"):
            yield offset, line
            offset += len(line) + 1

    def line_end(self, offset: int) -> int:
        end = self.text.find("\n", offset)
        return len(self.text) if end < 0 else end


def redact(text: str, sections: list[Section], hints: Iterable[str] = ()) -> Result:
    """`hints` are names suggested by something else, such as a language model."""
    doc = _Document(text, sections)
    _contacts(doc)
    _labelled_values(doc)
    _gender_age_family(doc)
    names = _candidate_names(doc)
    for hint in hints:
        if hint.strip() and hint in text:
            names.append(hint.strip())
    _other_people(doc, names)
    _remove_names(doc, names)
    _addresses(doc)
    _places_again(doc)
    _check_leftovers(doc, names)
    return Result(_merge(doc.spans), sorted(set(doc.unsure)))


def apply(text: str, spans: list[Redaction], start: int = 0, end: int | None = None) -> str:
    """The text between start and end with every span replaced by a token."""
    end = len(text) if end is None else end
    out, position = [], start
    for span in spans:
        if span.end <= start or span.start >= end:
            continue
        out += [text[position : max(span.start, position)], replacement(text, span)]
        position = max(position, min(span.end, end))
    return "".join([*out, text[position:end]])


def replacement(text: str, span: Redaction) -> str:
    """A token, except that salesman and saleswoman both become salesperson: the job matters."""
    job = re.fullmatch(r"(\w{3,}?)(?:wom[ae]n|m[ae]n)(ship)?", text[span.start : span.end], re.I)
    if span.label == "GENDER" and (neutral := NEUTRAL.get(text[span.start : span.end].lower())):
        return neutral
    if span.label == "GENDER" and job and job[1].lower() not in ("gentle",):
        return f"{job[1]}person{job[2] or ''}"
    return TOKEN[span.label]


class Blind:
    """The blind text, and where each position in it came from."""

    def __init__(self, text: str, spans: list[Redaction]) -> None:
        self.text = apply(text, spans)
        self._edges: list[tuple[int, int, int, int]] = []  # original start, end; blind start, end
        shift = 0
        for span in spans:
            start = span.start + shift
            end = start + len(replacement(text, span))
            self._edges.append((span.start, span.end, start, end))
            shift = end - span.end

    def to_blind(self, offset: int, closing: bool = False) -> int:
        shift = 0
        for start, end, blind_start, blind_end in self._edges:
            if offset <= start:
                break
            if offset < end:
                return blind_end if closing else blind_start
            shift = blind_end - end
        return offset + shift

    def to_original(self, offset: int, closing: bool = False) -> int:
        shift = 0
        for start, end, blind_start, blind_end in self._edges:
            if offset <= blind_start:
                break
            if offset < blind_end:
                return end if closing else start
            shift = end - blind_end
        return offset + shift

    def sections(self, sections: list[Section]) -> list[Section]:
        return [
            replace(s, start=self.to_blind(s.start), end=self.to_blind(s.end, closing=True))
            for s in sections
        ]


def _merge(spans: list[Redaction]) -> list[Redaction]:
    """Sorted and without overlaps; where two overlap, the longer one names the result."""
    out: list[Redaction] = []
    for span in sorted(spans, key=lambda s: (s.start, -s.end)):
        if out and span.start < out[-1].end:
            last = out[-1]
            label = span.label if span.end - span.start > last.end - last.start else last.label
            out[-1] = Redaction(label, last.start, max(last.end, span.end))
        else:
            out.append(span)
    return out


# Contact details


def _contacts(doc: _Document) -> None:
    for m in EMAIL.finditer(doc.text):
        doc.add("EMAIL", *m.span())
    for m in LINK.finditer(doc.text):
        if not doc.taken(*m.span()):
            doc.add("URL", *m.span())
    for m in BARE_DOMAIN.finditer(doc.text):
        if not doc.taken(*m.span()) and doc.personal(m.start()):
            doc.add("URL", *m.span())
    for m in HANDLE_LABEL.finditer(doc.text):
        if value := re.match(r"[^\s|,;]+", doc.text[m.end() :]):
            if doc.personal(m.start()) and not doc.taken(m.end(), m.end() + value.end()):
                doc.add("URL", m.start(), m.end() + value.end())
    for m in ID_LABEL.finditer(doc.text):
        value = re.match(r"(?=[^\n]{0,8}\d)[A-Z\d][A-Z\d \-/]{4,20}", doc.text[m.end() :])
        if value:
            doc.add("ID", m.end(), m.end() + value.end())
    for m in PHONE.finditer(doc.text):
        digits = sum(c.isdigit() for c in m[0])
        labelled = PHONE_LABEL.search(doc.text[max(m.start() - 24, 0) : m.start()])
        dates = POINT.sub("", m[0])
        looks_like_dates = sum(c.isdigit() for c in dates) < 5 or RANGE.fullmatch(m[0].strip())
        strong = m[0].startswith(("+", "(+", "00"))
        if doc.taken(*m.span()) or (looks_like_dates and not (strong or labelled)):
            continue
        if strong or labelled or digits >= 9 or doc.personal(m.start()):
            doc.add("PHONE", *m.span())


# "Label: value" lines


def _value(doc: _Document, start: int, multiline: bool = False) -> tuple[int, int]:
    """From after a label to the end of its value: a wide gap, a bar, or the line's end."""
    end = doc.line_end(start)
    if stop := re.search(r"\s\|\s|\s{3,}|\t|;\s", doc.text[start:end]):
        if stop.start() > 0:
            end = start + stop.start()
    if start >= doc.line_end(start) - 1 and multiline:
        end = doc.line_end(end + 1)  # the value sits on the next line
    while multiline and end < len(doc.text):
        following = doc.text[end + 1 : doc.line_end(end + 1)]
        starts_new = not following.strip() or LABEL_LIKE.match(following)
        if starts_new and not POSTCODE.search(following[-12:]):
            break
        if not following.strip() or heading_kind(following):
            break
        if re.match(r"\W*(?:[\w ]{2,20})\s*:", following) or EMAIL.search(following):
            break
        if not (STREET.search(following) or POSTCODE.search(following)
                or set(tokens(following)) & PLACES or doc.text[end - 1] == ","):  # fmt: skip
            break
        end = doc.line_end(end + 1)
    return start, end


def _next_line_value(doc: _Document, start: int) -> tuple[int, int]:
    """Tables put the value on the line after its label."""
    first, end = _value(doc, start)
    if not doc.text[first:end].strip() and end < len(doc.text):
        return _value(doc, end + 1)
    return first, end


def _labelled_values(doc: _Document) -> None:
    for m in DOB_LABEL.finditer(doc.text):
        after = doc.text[m.end() : m.end() + 45]
        if point := re.search(
            POINT.pattern + r"|\b\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*['\u2019]?\d{2,4}\b"
            r"|\b\d{4}[/.\-]\d{1,2}[/.\-]\d{1,2}\b", after, re.I,
        ):  # fmt: skip
            start = m.end() + point.start()
            whole = re.match(r"[\w/.\-]+(?:[ ,]{1,2}[\w'\u2019]+){0,3}", doc.text[start:])
            end = start + len(point[0])
            full = re.search(r"\d{4}[/.\-]\d{1,2}[/.\-]\d{1,2}", whole[0]) if whole else None
            doc.add("DOB", start, max(end, start + (full.end() if full else 0)))
    for m in re.finditer(r"(?i)\b(?:religion|caste|nationality|citizenship|gender|sex|"
                         r"marital status|civil status|date of birth|d\.?o\.?b\.?|father['\u2019]?s name|"
                         r"mother['\u2019]?s name|husband['\u2019]?s name|spouse['\u2019]?s name|name|address|age)"
                         r"\s*:?\s*\n", doc.text):  # fmt: skip
        _table_row(doc, m.group(0), m.end())
    for pattern, label in (
        (MARITAL_LABEL, "MARITAL"),
        (ORIGIN_LABEL, "NATIONALITY"),
        (re.compile(r"\b(?:gender|sex)" + _SEP, re.I), "GENDER"),
    ):
        for m in pattern.finditer(doc.text):
            start, end = _value(doc, m.end())
            value = doc.text[start:end]
            if label == "NATIONALITY" and not doc.personal(m.start()) and len(value) > 30:
                continue
            cut = re.match(r".{1,60}", value)
            doc.add(label, start, start + (cut.end() if cut else 0))
    for m in KIN_LABEL.finditer(doc.text):
        start, end = _value(doc, m.end())
        if person := PERSON.match(doc.text, start, end):
            doc.add("OTHER_NAME", *person.span())
        if m[1].lower() in ("husband", "wife", "spouse"):
            doc.add("GENDER", m.start(1), m.end(1))


def _table_row(doc: _Document, label: str, start: int) -> None:
    end = doc.line_end(start)
    value = doc.text[start:end]
    if not value.strip() or len(value) > 60 or LABEL_LIKE.match(value) or heading_kind(value):
        return
    name = label.lower()
    kinds = (
        (r"religion|caste|national|citizen", "NATIONALITY"), (r"gender|sex", "GENDER"),
        (r"marital|civil", "MARITAL"), (r"birth|d\.?o\.?b", "DOB"),
        (r"father|mother|husband|spouse", "OTHER_NAME"), (r"\bage\b", "AGE"),
        (r"address", "ADDRESS"), (r"name", "NAME"),
    )  # fmt: skip
    for pattern, kind in kinds:
        if re.search(pattern, name):
            doc.add(kind, start, end)
            if kind == "NAME":
                doc.named.append(value.strip())
            return


def _gender_age_family(doc: _Document) -> None:
    for m in MARITAL.finditer(doc.text):
        doc.add("MARITAL", *m.span())
    for m in re.finditer(r"(?i)(?<!\w)single(?!\w)", doc.text):
        line = doc.text[doc.text.rfind("\n", 0, m.start()) + 1 : doc.line_end(m.start())]
        if doc.personal(m.start()) and re.search(
            r"(?i)(?:^|[,;|/]\s*)single(?:\s*(?:[,;|/.]|$))", line
        ):
            doc.add("MARITAL", *m.span())
    for m in AGE.finditer(doc.text):
        group = 1 if m[1] else 2
        doc.add("AGE", *m.span(group))
    _loose_facts(doc)
    for m in SHORT_AGE.finditer(doc.text):
        if doc.personal(m.start()) and 16 <= int(m[1][:2]) <= 75:
            doc.add("AGE", *m.span(1))
    for m in GENDER.finditer(doc.text):
        if m[0].lower().startswith(("s/o", "d/o", "w/o", "h/o")):
            if person := re.compile(r"[\s.:]*").match(doc.text, m.end()):
                found = PERSON.match(doc.text, person.end())
                if found:
                    doc.add("OTHER_NAME", *found.span())
        if m[0].lower() == "postman" and doc.kind_at(m.start()) == "skills":
            continue  # the testing tool
        if re.search(r"(?:&|\band)\s+$", doc.text[: m.start()][-6:]) and m[0] in (
            "Sons",
            "Daughters",
            "Brothers",
        ):
            continue  # "Irani & Sons" is a company
        doc.add("GENDER", *m.span())
    for m in PRONOUN.finditer(doc.text):
        doc.add("GENDER", *m.span())
    for m in HONORIFIC.finditer(doc.text):
        doc.add("GENDER", *m.span())
    for m in ORIGIN.finditer(doc.text):
        doc.add("NATIONALITY", *m.span())


_NUMBER_WORD = re.compile(
    r"(?i)(?:twenty|thirty|forty|fifty|sixty)(?:[\s-](?:one|two|three|four|five|six|seven|eight|nine))?"
)
_WORK = ("experience", "education", "skills", "projects", "certifications", "awards", "languages")


def _loose_facts(doc: _Document) -> None:
    """Facts without a label, as in "F / 30 / Single / Muslim" or "Born 1990. Mizo, Baptist."."""
    for offset, line in doc.lines():
        if doc.kind_at(offset) in _WORK or re.match(
            r"(?i)\W*(?:languages?|linguistic|mother\s+tongue|speaks?)\b", line
        ):
            continue
        facts = [
            (offset + m.start(), m[0].strip())
            for m in re.finditer(r"[^,;|/.\u00b7\u2022\u2013\u2014]+", line)
            if m[0].strip()
        ]
        facts = [(at + len(re.match(r"\s*", doc.text[at:])[0]), fact) for at, fact in facts]  # type: ignore[index]
        found = 0
        for at, fact in facts:
            bare = re.sub(r"[()]", "", fact)
            words = tokens(bare)
            if re.fullmatch(r"(?i)single", bare):
                doc.add("MARITAL", at, at + len(fact))
            elif KIDS.search(fact) and doc.taken(offset, offset + len(line)):
                kids = KIDS.search(fact)
                if kids:
                    doc.add("MARITAL", at + kids.start(), at + kids.end())
            elif (
                words
                and words[0] not in ("religion", "nationality", "faith", "citizenship")
                and not (words[0] in ("sc", "st", "oc", "bc", "nt") and not bare.isupper())
                and all(w in COMMUNITIES for w in words)
            ) and not re.search(r"\d", fact):
                doc.add("NATIONALITY", at, at + len(fact))
            elif _NUMBER_WORD.fullmatch(bare):
                doc.add("AGE", at, at + len(fact))
            else:
                continue
            found += 1
        if not found and not doc.taken(offset, offset + len(line)):
            continue
        beside = found or any(
            s.label in ("MARITAL", "NATIONALITY", "GENDER", "AGE")
            and offset <= s.start < offset + len(line)
            for s in doc.spans
        )
        for at, fact in facts:
            if beside and re.fullmatch(r"[1-6]\d(?:\s*(?:years?|yrs?|y/?o))?", fact):
                doc.add("AGE", at, at + len(fact))
            elif beside and re.fullmatch(r"[MF]", fact):
                doc.add("GENDER", at, at + len(fact))


# Names


def _pieces(line: str) -> Iterator[tuple[int, str]]:
    """Parts of a header line that stand on their own."""
    position = 0
    for m in re.finditer(
        r"\s*(?:\||\u00b7|\u2022|;|/|,|\t|\s{3,}|\s[-\u2013\u2014]\s|\()\s*|$", line
    ):
        if line[position : m.start()].strip():
            yield position, line[position : m.start()]
        position = m.end()


def _looks_like_name(text: str, lower_case_ok: bool = False, job_ok: bool = False) -> bool:
    text = re.sub(r"[\"\u201c\u201d]", "", text.strip().strip("().,"))
    parts = [p for p in text.split() if len(p.strip(".")) > 1] or text.split()[:1]
    if not 1 <= len(parts) <= 5 or not re.fullmatch(
        r"[^\W\d_]+[^\W\d_.'\u2019\s-]*(?:[\s.'\u2019-]+[^\W\d_]+\.?)*\.?", text
    ):
        return False
    lowered = tokens(text)
    if any(w in NOT_A_NAME for w in lowered) or heading_kind(text):
        return False
    if (is_job_title(text) and not job_ok) or (len(text.split()) > 1 and is_organisation(text)):
        return False
    if (lowered and all(w in PLACES for w in lowered)) or all(w in TECH_WORDS for w in lowered):
        return False
    particles = {"bin", "binti", "al", "el", "de", "da", "van", "von", "der", "den", "di", "le",
                 "la", "du", "dos", "bint", "ibn", "ul", "ur", "e"}  # fmt: skip
    capital = all(p[0].isupper() or p.lower() in particles for p in parts)
    return capital or (lower_case_ok and text == text.lower())


def _candidate_names(doc: _Document) -> list[str]:
    found: list[str] = list(doc.named)
    for m in NAME_LABEL.finditer(doc.text):
        before = doc.text[max(m.start() - 12, 0) : m.start()].lower()
        if re.search(
            r"(?:father|mother|husband|wife|spouse|guardian|company|file)['\u2019s]*\s*$", before
        ):
            continue
        start, end = _next_line_value(doc, m.end())
        value = re.sub(HONORIFIC.pattern, " ", doc.text[start:end]).strip()
        value = re.split(r"\s{2,}|[,(|]|(?<=[a-z]{2})\.\s", value)[0].strip(" .")
        if value and len(value.split()) <= 6 and not any(c.isdigit() for c in value):
            found.append(value)

    for m in CALLED.finditer(doc.text):
        called = PERSON.match(HONORIFIC.sub(lambda t: " " * len(t[0]), doc.text), m.end())
        called = called or re.compile(r"[a-z]{3,}").match(doc.text, m.end())
        if called:
            found.append(called[0].strip(" ."))

    for offset, line in [*doc.lines()][:6]:
        if re.fullmatch(r"\s*(?:[A-Z]\s{1,4}){3,}[A-Z]\s*", line):  # J A N E   D O E
            found.append(" ".join("".join(w.split()) for w in re.split(r"\s{2,}", line.strip())))
            doc.add("NAME", offset, offset + len(line))

    labelled = bool(found)
    handles = " ".join(
        doc.text[s.start : s.end].lower() for s in doc.spans if s.label in ("EMAIL", "URL")
    )
    scored: list[tuple[float, str]] = []
    seen_lines = 0
    for offset, line in doc.lines():
        if not line.strip():
            continue
        seen_lines += 1
        if seen_lines > 14:
            break
        clean = HONORIFIC.sub(lambda m: " " * len(m[0]), line)
        clean = re.sub(
            r"(?i)^\s*(?:resume|r\u00e9sum\u00e9|cv|c\.v\.|curriculum\s+vitae|bio-?\s?data|profile)\s*(?:of|for|[:\-\u2013|])\s*",
            lambda m: " " * len(m[0]), clean,
        )  # fmt: skip
        clean = re.sub(rf"^\s*{TITLE}\s+", lambda m: " " * len(m[0]), clean)
        clean = re.sub(r"(?i)\s+[sdwh]/o\b.*", "", clean)
        for at, piece in _pieces(clean):
            if doc.taken(offset + at, offset + at + len(piece)):
                continue
            matches = sum(1 for w in tokens(piece) if len(w) > 2 and w in handles)
            words = piece.split()
            # Baker, Cook and Porter are surnames too. The email says so, or the first line does.
            first = seen_lines == 1 and 2 <= len(words) <= 4
            if not _looks_like_name(
                piece,
                lower_case_ok=matches > 0 or seen_lines == 1,
                job_ok=first or (matches > 1 and matches == len(words)),
            ):
                continue
            alone = not re.sub(r"[\W_]", "", clean[:at] + clean[at + len(piece) :])
            score = 3.0 * matches + (2 if 2 <= len(words) <= 4 else 0) + (1.5 if alone else 0)
            score -= 0.35 * seen_lines
            score -= 3 if is_job_title(piece) else 0
            score += 1.5 if seen_lines == 1 else 0
            if doc.kind_at(offset) not in ("header", "personal"):
                score -= 3
            if any(w in PLACES for w in tokens(piece)):
                score -= 2
            scored.append((score, piece.strip().strip("().,")))
    if scored:
        best = max(scored, key=lambda item: item[0])
        if best[0] > 0.5 or not found:
            found.append(best[1])
        if best[0] < 1 and not labelled:
            doc.unsure.append("no_name")
    # A signature: the last lines of a declaration, often in brackets.
    tail = [(o, ln) for o, ln in doc.lines() if ln.strip()][-4:]
    known = {w for name in found for w in tokens(name) if len(w) > 2}
    for _, line in tail:
        value = line.strip().strip("()")
        if _looks_like_name(value) and (known & set(tokens(value)) or not found):
            found.append(value)
    if not found:
        doc.unsure.append("no_name")
    return found


def _remove_names(doc: _Document, names: list[str]) -> None:
    parts = {w for name in names for w in re.findall(r"[^\W\d_]+", name)}
    lower_case_name = any(name == name.lower() for name in names)
    full = {w.lower() for w in parts if len(w) > 1}
    if not full:
        return
    for name in sorted(set(names), key=len, reverse=True):
        pattern = r"[\s.\-]+".join(map(re.escape, re.findall(r"[^\W\d_]+", name)))
        flags = 0 if lower_case_name and " " not in name else re.I
        if len(pattern) > 2:
            for m in re.finditer(rf"(?<!\w){pattern}(?!\w)", doc.text, flags):
                single = " " not in name.strip()
                if single and _reads_as_word(doc, m.start(), m.end()):
                    continue
                doc.add("NAME", *m.span())
    for name in names:
        letters = "".join(w[0] for w in re.findall(r"[^\W\d_]+", name)).upper()
        if len(letters) >= 3:
            for m in re.finditer(rf"(?<!\w){letters}(?!\w)", doc.text):
                doc.add("NAME", *m.span())
    nicknames = {
        w
        for w in re.findall(r"(?<!\w)[A-Z][a-z]{2,}(?!\w)", doc.text)
        for part in full
        if len(part) >= 6 and w.lower() != part and len(w) >= 4
        and (part.startswith(w.lower()) or part.endswith(w.lower()))
        and w.lower() not in WORD_NAMES | TECH_WORDS and not is_job_title(w)
        and not heading_kind(w)
    }  # fmt: skip
    full |= {n.lower() for n in nicknames}
    for m in re.finditer(r"(?<![\w@])[^\W\d_]+(?!\w)", doc.text):
        word = m[0]
        if word.lower() not in full or len(word) < 2:
            continue
        if doc.taken(*m.span()):
            continue
        if not (word[0].isupper() or (lower_case_name and word == word.lower())):
            continue
        if len(word) < 3 and not _next_to_name(doc, m.start(), m.end()):
            continue
        if _inside_organisation(doc, m.start(), m.end()):
            continue
        if _reads_as_word(doc, m.start(), m.end()):
            if not (doc.kind_at(m.start()) == "skills" and word.lower() in TECH_WORDS):
                doc.unsure.append("word_name")
            continue
        doc.add("NAME", *m.span())
    _take_initials(doc)


def _inside_organisation(doc: _Document, start: int, end: int) -> bool:
    """ "Lakshmi Vidyalaya Public School" is an employer, even if the teacher is Lakshmi."""
    after = re.match(r"(?:[ &]+(?:[A-Z][\w'\u2019.]*|of|and|&)){1,4}", doc.text[end:])
    if after and is_organisation(after[0]):
        return True
    before = re.search(r"(?:[A-Z][\w'\u2019.]*[ &]+){1,3}$", doc.text[max(start - 40, 0) : start])
    following = re.match(r"[ ]*(?:&|and)?[ ]*[A-Z]?[\w.]*", doc.text[end:])
    return bool(before and "&" in before[0]) or bool(
        following and following[0].strip().startswith(("&", "and Sons", "Ltd", "Pvt"))
    )


def _next_to_name(doc: _Document, start: int, end: int) -> bool:
    return any(
        s.label in ("NAME", "GENDER")
        and (0 <= start - s.end <= 2 or 0 <= s.start - end <= 2)
        and "\n" not in doc.text[min(s.end, end) : max(start, s.start)]
        for s in doc.spans
    )


_MONTHS = frozenset(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september"]
)
_VERB = re.compile(
    r"is|was|has|had|does|did|writes|leads|led|works|worked|runs|ran|builds|built|joined|brings|holds|"
    r"enjoys|specialises|specializes|believes|manages|managed|teaches|speaks|loves|also|can|"
    r"designs|makes|helps|started|began|spent|moved|lives|cooks|sells|studied|tastes|keeps|never|"
    r"treats|explains|stays|knows|gets|takes|handles|plans|cares|trains|drives|likes|wants|grew|who|"
    r"became|came|served|serves|reads|closes|fixes|turned|learned|learnt|delivers|delivered|oversees"
)


def _reads_as_word(doc: _Document, start: int, end: int) -> bool:
    """For names that are also words: does this use read as the word?"""
    word = doc.text[start:end].lower()
    if word not in WORD_NAMES and word not in TECH_WORDS:
        # Seen in lower case elsewhere, so it is a word in this document too.
        if not re.search(rf"(?<![\w@./-]){re.escape(word)}(?![\w@-])", doc.text):
            return False
        if doc.text[start:end].islower() is False:
            return False
    if _next_to_name(doc, start, end) or re.match(r"['\u2019]s\b", doc.text[end:]):
        return False
    line_start = doc.text.rfind("\n", 0, start) + 1
    line = doc.text[line_start : doc.line_end(start)]
    if line.strip(" ().,") == doc.text[start:end] and doc.kind_at(start) != "skills":
        return False  # alone on a line: a title or a signature
    if doc.kind_at(start) == "skills" and len(line.split()) < 7:
        return True
    if re.search(
        r"(?:^|\n)(?:About|Meet|Hi,? I(?:'|\u2019)?a?m|I am)\s+$",
        doc.text[max(start - 14, 0) : start],
    ):
        return False
    before = doc.text[line_start:start]
    after = doc.text[end : doc.line_end(start)]
    opens = not before.strip(" \"\u201c'\u2018(") or before.rstrip().endswith(
        (".", ":", "!", "?", "\u2013")
    )
    follows = re.match(r"\s+(\w+)", after)
    verb = bool(follows and _VERB.fullmatch(follows[1]))
    if re.search(r"[\"\u201c]\s*$", before):
        return not (verb or (follows and re.fullmatch(r"[a-z]{3,}s", follows[1])))
    if word in TECH_WORDS:
        return not verb
    if re.match(r"\s+(?:\d|[A-Z])", after) or re.search(
        r"(?<![\w])(?!(?:When|If|As|The|Yes|No|For|With|Ask|And|But|That|Our|My|Since|Then)\s)[A-Z][\w&]*\s$",
        before,
    ):
        return True  # April 2021, Hope Centre: part of a date or a longer name
    if word in PLACES or word in _MONTHS:
        placed = re.search(r"\b(?:in|at|to|from|near|until|since|by|and|of)\s+(?:the\s+)?$", before)
        return bool(placed or re.match(r",\s*[A-Z]|\s+and\s+[A-Z]", after))
    if opens:
        return not verb
    return False  # a capital in the middle of a sentence


def _take_initials(doc: _Document) -> None:
    """Add a loose initial or a second surname beside a name already found."""
    for span in list(doc.spans):
        if span.label != "NAME":
            continue
        start, end = span.start, span.end
        if m := re.search(r"(?<!\w)(?:[A-Z]\.?\s?){1,3}$", doc.text[max(start - 9, 0) : start]):
            if "\n" not in m[0]:
                start -= len(m[0])
        if m := re.search(rf"(?<!\w){TITLE}[ ]+$", doc.text[max(start - 12, 0) : start]):
            start -= len(m[0])
        if m := re.match(r"(?:[ ][A-Z]\.?(?!\w)){1,2}", doc.text[end:]):
            end += m.end()
        if (start, end) != (span.start, span.end):
            doc.spans.append(Redaction("NAME", start, end))


def _other_people(doc: _Document, names: list[str]) -> None:
    for m in OTHER_PERSON.finditer(doc.text):
        title = HONORIFIC.match(doc.text, m.end())
        start = title.end() + 1 if title else m.end()
        person = PERSON.match(doc.text, start, doc.line_end(start))
        if person and _looks_like_name(_without_title(person[0])):
            doc.add("OTHER_NAME", *person.span())
    for m in TAUGHT.finditer(doc.text):
        person = PERSON.match(doc.text, m.end(), doc.line_end(m.end()))
        if person and len(person[0].split()) >= 2 and _looks_like_name(person[0]):
            doc.add("OTHER_NAME", *person.span())
    for m in re.finditer(r"(?<!\w)(?:Dr|Prof|Professor|Adv|Rev|Fr|Justice)\.?\s+", doc.text):
        person = PERSON.match(doc.text, m.end(), doc.line_end(m.end()))
        if person and not doc.taken(*person.span()) and doc.kind_at(m.start()) != "header":
            if _looks_like_name(person[0]):
                doc.add("OTHER_NAME", *person.span())
    for m in HONORIFIC.finditer(doc.text):
        if doc.kind_at(m.start()) in ("header", "summary", "declaration", "personal"):
            continue
        person = PERSON.match(doc.text, m.end() + 1, doc.line_end(m.end()))
        if person and _looks_like_name(person[0]):
            doc.add("OTHER_NAME", *person.span())
    own = {w for name in names for w in tokens(name) if len(w) > 2}
    for m in CITED.finditer(doc.text):
        if doc.kind_at(m.start()) not in ("experience", "skills"):
            mine = own & set(tokens(m[0]))
            doc.add("NAME" if mine else "OTHER_NAME", m.start(), m.end())
    for offset, line in doc.lines():
        # "... said so." Savio Gracias, CTO, Some Company
        for quote in AFTER_QUOTE.finditer(line):
            person = PERSON.match(line, quote.end())
            if (
                person
                and re.match(r"\s*,\s*\w", line[person.end() :])
                and len(person[0].split()) > 1
            ):
                rest = line[person.end() : person.end() + 50]
                if _looks_like_name(person[0]) and is_job_title(rest):
                    doc.add("OTHER_NAME", offset + person.start(), offset + person.end())
        # The foreman, Jagdish Prasad Suthar, gave me ... / Head Chef Lorenzo Batti will ...
        if len(line.split()) < 7:
            continue
        for word in re.finditer(r"(?<![\w-])[A-Za-z]{4,}(?:,\s*|\s+|:\s*)(?=[A-Z])", line):
            if not is_job_title(word[0]) or (
                doc.kind_at(offset) == "experience" and "," in word[0]
            ):
                if "foreman" not in word[0].lower():
                    continue
            person = PERSON.match(line, word.end())
            follows = person and re.match(r"(?:,|\s+(?:[a-z]+|\[|\())", line[person.end() :])
            if person and follows and 2 <= len(person[0].split()) <= 4:
                if _looks_like_name(person[0]) and not heading_kind(person[0]):
                    doc.add("OTHER_NAME", offset + person.start(), offset + person.end())
    for m in re.finditer(r"\bChambers\s+of\s+", doc.text):
        if person := PERSON.match(doc.text, m.end(), doc.line_end(m.end())):
            doc.add("OTHER_NAME", *person.span())
    for m in re.finditer(r"(?<!\w)Sr\.\s+", doc.text):  # a nun or senior nurse, not "Sr. Engineer"
        person = PERSON.match(doc.text, m.end(), doc.line_end(m.end()))
        if person and _looks_like_name(person[0]) and doc.kind_at(m.start()) == "references":
            doc.add("GENDER", m.start(), m.end())
    for section in doc.sections:
        if section.kind != "references":
            continue
        for offset, line in doc.lines():
            if not section.start <= offset < section.end or heading_kind(line):
                continue
            body = re.sub(r"^[\s\d.)\-\u2022*]+", lambda m: " " * len(m[0]), line)
            body = HONORIFIC.sub(lambda m: " " * len(m[0]), body)
            for at, piece in _pieces(body):
                text = _without_title(piece)
                shift = len(piece) - len(text)
                if len(text.split()) >= 1 and _looks_like_name(text):
                    if not any(w in PLACES for w in tokens(text)):
                        doc.add("OTHER_NAME", offset + at + shift, offset + at + len(piece))
                        break


def _without_title(text: str) -> str:
    return re.sub(rf"^\s*{TITLE}\s+", "", text)


# Addresses


def _addresses(doc: _Document) -> None:
    for m in ADDRESS_LABEL.finditer(doc.text):
        in_work = doc.kind_at(m.start()) in ("experience", "education", "projects", "skills")
        lower = doc.text == doc.text.lower()
        if in_work or (
            not lower and not re.match(r"[A-Z\d#]", doc.text[m.end() : m.end() + 1] or "A")
        ):
            continue
        start, end = _value(doc, m.end(), multiline=True)
        if doc.kind_at(m.start()) == "summary":
            place = re.match(r"[A-Z][\w-]+(?:,? [A-Z][\w-]+){0,2}", doc.text[start:end])
            end = start + (place.end() if place else 0)
        doc.add("ADDRESS", start, end)
    previous: tuple[int, int] | None = None  # the last address-like piece, to join lines
    for offset, line in doc.lines():
        if not line.strip() or not doc.personal(offset) or heading_kind(line):
            previous = None
            continue
        hit = False
        for at, piece in _bar_pieces(line):
            start, end = offset + at, offset + at + len(piece)
            words = set(tokens(piece))
            if doc.taken(start, end) and not POSTCODE.search(piece):
                continue
            if is_job_title(piece) and not POSTCODE.search(piece):
                continue
            street = STREET.search(piece) and (any(c.isdigit() for c in piece) or "," in piece)
            near = bool(words & PLACES) and len(piece.split()) <= 6 and not is_organisation(piece)
            if POSTCODE.search(piece) or street or near:
                label = re.match(r"[\w\s.'\u2019-]{2,25}?\s*[:]\s*", piece)
                doc.add("ADDRESS", start + (label.end() if label else 0), end)
                if previous and previous[1] + 1 >= offset:
                    doc.add("ADDRESS", *previous)
                hit = True
        ends_open = line.rstrip().endswith(",") and not hit
        candidate = ends_open and not doc.taken(offset, offset + len(line))
        previous = (offset, offset + len(line)) if candidate else None


def _places_again(doc: _Document) -> None:
    """The home town once more beside the signature."""
    towns = {
        w
        for s in doc.spans
        if s.label == "ADDRESS"
        for w in re.findall(r"[A-Z][a-z]{3,}", doc.text[s.start : s.end])
    }
    tail = [(o, ln) for o, ln in doc.lines() if ln.strip()][-6:]
    for offset, line in [
        *tail,
        *((o, ln) for o, ln in doc.lines() if doc.kind_at(o) == "personal"),
    ]:
        for m in re.finditer(r"[A-Z][a-z]{3,}", line):
            alone = line.strip() == m[0] or re.search(r"\b(?:at|in)\s+$", line[: m.start()])
            if m[0] in towns and alone:
                doc.add("ADDRESS", offset + m.start(), offset + m.end())


def _bar_pieces(line: str) -> Iterator[tuple[int, str]]:
    position = 0
    for m in re.finditer(r"\s*(?:\||\u00b7|\u2022|\s[\u2013\u2014]\s|\s{3,}|\t)\s*|$", line):
        piece = line[position : m.start()]
        # An email or phone in a comma-separated line should not hide the town beside it.
        if EMAIL.search(piece) or PHONE.search(piece):
            inner = 0
            for c in re.finditer(r",\s*|$", piece):
                if piece[inner : c.start()].strip():
                    yield position + inner, piece[inner : c.start()]
                inner = c.end()
        elif piece.strip():
            yield position, piece
        position = m.end()


def _check_leftovers(doc: _Document, names: list[str]) -> None:
    for m in PHONE.finditer(doc.text):
        if not doc.taken(*m.span()) and not RANGE.search(m[0]):
            if sum(c.isdigit() for c in POINT.sub("", m[0])) >= 7:
                doc.unsure.append("digits_left")
    for section in doc.sections:
        if section.kind not in ("declaration", "references", "personal"):
            continue
        for offset, line in doc.lines():
            if section.start <= offset < section.end and not heading_kind(line):
                body = line.strip()
                start = offset + line.index(body) if body else offset
                if len(body.split()) in (2, 3) and _looks_like_name(body):
                    if not doc.taken(start, start + len(body)):
                        doc.unsure.append("person_left")
