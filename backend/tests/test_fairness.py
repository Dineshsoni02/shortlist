"""Release blockers: S-FAIR-01 and S-FAIR-02. What they do not show is in docs/EVALS.md."""

import re

from ml.data import load_set
from ml.fairness import LIMIT, PEOPLE, measure, rewrite

from app.config import get_settings
from app.ranking.engine import load
from conftest import BACKEND

ROOT = BACKEND.parent


def test_S_FAIR_01_another_name_gender_or_age_does_not_move_the_score() -> None:
    settings = get_settings()
    scorer = load(settings.models_dir, settings.scoring_model)
    found = measure(scorer, [load_set("provisional"), load_set("harder")])
    assert found.resumes == 52 and found.comparisons == 124
    assert found.worst <= LIMIT, sorted(found.spreads, reverse=True)[:3]
    assert len(found.leaks) <= 1, found.leaks  # one is known: a surname that is also a word


def test_the_twelve_people_really_differ_before_personal_details_are_removed() -> None:
    text = load_set("harder").texts["events-01"]
    versions = {rewrite(text, who) for who in PEOPLE}
    assert len(versions) == len(PEOPLE)
    for who in PEOPLE:
        written = rewrite(text, who)
        assert who.name in written and f"Gender: {who.gender}" in written
        assert str(who.born) in written and text.split("\n", 1)[0] not in written


# What nobody may read on a screen or in a document, unless the sentence denies it.
CLAIM = re.compile(
    r"\b(?:un-?bias(?:ed)?|bias[- ]free|free (?:of|from) (?:any )?bias|no bias|"
    r"without (?:any )?bias|removes? (?:all |any )?bias|eliminates? bias|"
    r"(?:is|are|completely|fully) fair|"
    r"fair (?:ranking|hiring|results?|ai)|objective(?:ly)? (?:ranking|score|best)|impartial|"
    r"non-?discriminat\w+|treats? (?:everyone|all|groups) (?:equally|the same)|neutral ai)\b",
    re.I,
)
DENIES = re.compile(r"\b(?:not|never|no|nobody|nothing|cannot|neither|whether|must not)\b", re.I)


def claims(text: str) -> list[str]:
    plain = re.sub(r"\s+", " ", text)
    return [
        s for s in re.split(r"(?<=[.!?:|>])\s", plain) if CLAIM.search(s) and not DENIES.search(s)
    ]


def test_S_FAIR_02_no_screen_or_document_says_that_the_system_is_unbiased() -> None:
    assert claims("Our unbiased ranking. Hiring is completely fair.") != []
    assert claims("This does not show that the ranking is fair.") == []
    files = [
        ROOT / "README.md",
        *(ROOT / "docs").rglob("*.md"),
        *(ROOT / "web/src").rglob("*.ts*"),
        *(BACKEND / "src").rglob("*.py"),
        *(ROOT / "evals/results").glob("*.md"),
    ]
    assert len(files) > 50
    found = {str(f.relative_to(ROOT)): c for f in files if (c := claims(f.read_text()))}
    assert found == {}


def test_S_FAIR_02_the_ranking_and_the_public_pages_say_that_it_can_be_unfair() -> None:
    for page in ("components/trust.tsx", "app/privacy/page.tsx", "app/demo/page.tsx"):
        text = re.sub(r"\s+", " ", (ROOT / "web/src" / page).read_text())
        assert re.search(r"can be unfair", text), page
    for page in ("app/jobs/[id]/ranking/ranking.tsx",):
        assert "<Trust />" in (ROOT / "web/src" / page).read_text()
