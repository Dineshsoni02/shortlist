"""Split a resume into sections by its headings."""

import re
from dataclasses import dataclass

from app.parsing.model import Line

# Whole headings after lower-casing and removing punctuation.
_HEADINGS: dict[str, str] = {
    "experience": """experience; work experience; professional experience; employment;
        employment history; work history; career history; career; professional background;
        experience summary; relevant experience; internships; internship; internship experience;
        teaching experience; clinical experience; industry experience; work; roles; practice;
        work done so far; positions held; where i have worked; job history; past roles;
        professional journey; career path; engagements; assignments; employment record;
        previous employment; current employment; field experience; site experience;
        industrial training; work and internships; experience and internships; jobs""",
    "education": """education; educational qualifications; educational qualification;
        academic qualifications; academic qualification; qualifications; academics;
        academic background; educational background; academic details; degrees; studies;
        school; schooling; education and training; training and education; academic record;
        academic profile; education details; scholastic record; academic history;
        professional qualifications; educational details; education and certifications""",
    "skills": """skills; technical skills; key skills; core skills; core competencies;
        competencies; skill set; skillset; tools; tools and technologies; technologies;
        technical proficiency; technical expertise; areas of expertise; expertise; stack;
        tech stack; what i use; areas; strengths; key strengths; professional skills;
        software; software skills; computer skills; it skills; areas of practice; proficiencies;
        technical summary; skills and tools; tools i use; what i know; specialities;
        specialties; specialisations; specializations; toolkit; practice areas; soft skills;
        computer proficiency; skills summary; clinical skills; capabilities""",
    "projects": """projects; personal projects; academic projects; key projects;
        selected projects; project work; project experience; side projects; selected work;
        portfolio; project details""",
    "summary": """summary; profile; professional summary; career summary; objective;
        career objective; about; about me; professional profile; executive summary; bio;
        overview; personal statement; introduction; profile summary; who i am;
        key achievements; highlights; career highlights""",
    "personal": """personal details; personal information; personal profile; personal;
        personal data; personal particulars; bio data; biodata; contact; contact details;
        contact information; other details; personal dossier; family details; get in touch;
        family background; personal info; particulars; address""",
    "references": "references; referees; reference; professional references",
    "certifications": """certifications; certificates; certification; licenses; licences;
        licenses and certifications; courses; training; trainings; registrations; registration;
        professional development; workshops; memberships; professional memberships;
        certifications and training; courses and certifications; licence; affiliations""",
    "awards": """awards; achievements; honours; honors; awards and achievements; publications;
        accomplishments; recognition; extracurricular activities; extra curricular activities;
        volunteering; volunteer work; activities; volunteer experience; talks; patents;
        co curricular activities; leadership; community; awards and honours; service""",
    "languages": "languages; languages known; language skills; language proficiency",
    "interests": "interests; hobbies; hobbies and interests; interests and hobbies; outside work",
    "declaration": "declaration; undertaking",
}  # fmt: skip

HEADINGS = {
    " ".join(name.split()): kind
    for kind, names in _HEADINGS.items()
    for name in names.replace("\n", " ").split(";")
}


@dataclass(frozen=True)
class Section:
    kind: str
    heading: str
    start: int  # offsets into the document text
    end: int
    page: int


def heading_kind(text: str) -> str | None:
    """The section kind if the whole line is a heading, else None."""
    if len(text) > 60:
        return None
    words = re.sub(r"[^\w\s&/]", " ", text.replace("&", " and ").replace("/", " ")).lower()
    words = re.sub(r"^\s*(\d{1,2}|[ivx]{1,4})\s+(?=\w)", "", words)  # "3. Education"
    name = " ".join(words.split())
    return HEADINGS.get(name) or HEADINGS.get(re.sub(r"^my ", "", name))


def _inline_kind(text: str, current: str) -> str | None:
    """The kind of a one-line section such as "Skills: Python, R"."""
    label, colon, rest = text.partition(":")
    kind = heading_kind(label) if colon and rest.strip() else None
    if kind not in ("skills", "summary", "education"):
        return None
    # "Technologies: Java" under a job describes that job.
    inside = current in ("experience", "projects", "skills")
    return kind if ("skill" in label.lower() and current != "skills") or not inside else None


def assemble(lines: list[Line]) -> tuple[str, list[int], list[Section]]:
    """The document text, the start offset of each line, and its sections."""
    text = ""
    starts: list[int] = []
    for i, line in enumerate(lines):
        if i:
            text += "\n\n" if line.gap or heading_kind(line.text) else "\n"
        starts.append(len(text))
        text += line.text
    sections: list[Section] = []
    kind, heading, start, page = "header", "", 0, 1
    for i, line in enumerate(lines):
        found = heading_kind(line.text) if i + 1 < len(lines) else None
        if found := found or _inline_kind(line.text, kind):
            if starts[i] > start:
                sections.append(
                    Section(kind, heading, start, len(text[: starts[i]].rstrip()), page)
                )
            kind, heading, start, page = found, line.text, starts[i], line.page
    if text:
        sections.append(Section(kind, heading, start, len(text), page))
    return text, starts, sections
