"""S-EXT-03: years of experience, against values worked out by hand."""

from datetime import date

import pytest

from app.dates import RANGE, Month, experience, parse_point

TODAY = date(2026, 1, 15)


@pytest.mark.parametrize(
    ("periods", "months", "approximate"),
    [
        # Jan 2020 to Mar 2020 covers January, February and March.
        ([("Jan 2020", "Mar 2020")], 3, False),
        # 2018-01..2019-12 is 24; 2019-07..2020-06 adds only 2020-01..06.
        ([("Jan 2018", "Dec 2019"), ("Jul 2019", "Jun 2020")], 30, False),
        # One inside the other adds nothing.
        ([("01/2015", "12/2018"), ("03/2016", "05/2016")], 48, False),
        # A gap: 12 + 6, the empty year between is not counted.
        ([("Jan 2018", "Dec 2018"), ("Jan 2020", "Jun 2020")], 18, False),
        # Present is January 2026: 2025-02..2026-01.
        ([("Feb 2025", "Present")], 12, False),
        # Years only: January 2016 up to January 2018.
        ([("2016", "2018")], 24, True),
        ([("2016", "present")], 121, True),
        # The same year at both ends counts as at least a month.
        ([("2019", "2019")], 1, True),
        # Mixed: 2019-01..2020-03.
        ([("2019", "Mar 2020")], 15, True),
        ([], 0, False),
    ],
)
def test_S_EXT_03_months_match_hand_computed_values(
    periods: list[tuple[str | None, str | None]], months: int, approximate: bool
) -> None:
    result = experience(periods, TODAY)
    assert (result.months, result.approximate, result.unreadable) == (months, approximate, 0)


def test_S_EXT_03_senseless_dates_are_reported_not_guessed() -> None:
    result = experience(
        [("Mar 2020", "Jan 2019"), ("soon", "later"), ("2030", "Present"), ("Jan 2020", None)],
        TODAY,
    )
    assert (result.months, result.unreadable) == (0, 4)


@pytest.mark.parametrize(
    ("written", "year", "month"),
    [
        ("January 2020", 2020, 1),
        ("Sept. 2019", 2019, 9),
        ("Apr'21", 2021, 4),
        ("Dec '98", 1998, 12),
        ("07/2018", 2018, 7),
        ("2018-07", 2018, 7),
        ("04.2023", 2023, 4),
        ("14/08/2019", 2019, 8),
        ("12-Nov-2012", 2012, 11),
        ("Q3 2014", 2014, 7),
        ("2017", 2017, None),
    ],
)
def test_ways_to_write_a_date(written: str, year: int, month: int | None) -> None:
    assert parse_point(written) == Month(year, month)


@pytest.mark.parametrize("text", ["9000-2018", "2018", "version 3.2019", "1 to 5", "May to go"])
def test_things_that_are_not_periods(text: str) -> None:
    assert RANGE.search(text) is None
