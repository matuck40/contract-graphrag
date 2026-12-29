"""Tests for the end date computed from a term ("three years from the
Effective Date"). The sentences are real, from the dev contracts."""

from datetime import date

import pytest

from contract_graphrag.graph_model.term_end import term_end

EFFECTIVE, AGREEMENT = date(2012, 11, 2), date(2015, 12, 11)


def end(text, effective=EFFECTIVE, agreement=AGREEMENT):
    return term_end(text, effective_date=effective, agreement_date=agreement)


@pytest.mark.parametrize(
    "text, expected",
    [
        # Counted from the Effective Date.
        ("The term will commence on the Effective Date and continue for a period of three (3) years",
         date(2015, 11, 2)),
        ("This Agreement shall continue until five (5) years following the Effective Date", date(2017, 11, 2)),
        ("shall commence on the Effective Date of this Agreement and shall remain in effect for a period of 5 years "
         '("Initial Term"). Thereafter, it shall be renewed on a one (1) year basis', date(2017, 11, 2)),
        ("shall begin on the Effective Date and shall end fifteen months therefrom.", date(2014, 2, 2)),
        ("The term shall be five years commencing on the Effective Date", date(2017, 11, 2)),
        ("shall continue until the four-year anniversary of the Effective Date", date(2016, 11, 2)),
        # Counted from the date of the agreement.
        ("the term of this Agreement is three (3) years from the Execution Date", date(2018, 12, 11)),
        ("The term is twelve (12) months from the date hereof, and will be renewed", date(2016, 12, 11)),
        ("effective upon the date first written above and shall remain in full force for a period of two years (2)",
         date(2017, 12, 11)),
        # The contract says the day before, so it is the day before.
        ("the Effective Date through the day prior to the second anniversary of the Effective Date", date(2014, 11, 1)),
        ("until the day before the second anniversary of the Effective Date", date(2014, 11, 1)),
        # The same end, said twice; a right to end it earlier does not move it.
        ("five years from the Effective Date (the fifth anniversary of the Effective Date)", date(2017, 11, 2)),
        ("shall, unless terminated earlier, continue for five (5) years from the Effective Date", date(2017, 11, 2)),
    ],
)  # fmt: skip
def test_a_plain_term_has_an_end_date(text, expected):
    assert end(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        # It hangs on an event, not on a date we have.
        "until the date that is six (6) months after transition of the TPA Services for the New Customers",
        'will begin on the Effective Date and will end three (3) years from the date the Application ("Launch Date")',
        "the term will not be shorter than two (2) years after the display of the first of Client's banners",
        "for a period of twelve (12) months immediately following the termination of its consultancy",
        "will begin on the Effective Date and will end on the second (2nd) anniversary of the Commencement Date.",
        # Two possible ends.
        "shall expire on the later of (i) five (5) years from the date hereof, or (ii) the completion of the Services",
        "shall expire upon the earlier of (i) the first anniversary of the Effective Date and (ii) the sale of Shares",
        # Only a limit (written by hand, from the review of phase 18).
        "for not less than two years from the Effective Date",
        "for no less than two years from the Effective Date",
        "for a minimum of three years from the Effective Date",
        "ten years after the Effective Date or upon FDA approval, whichever is later",
        # A length that is not the term.
        "Either party may terminate after two years from the Effective Date",
        "no termination may occur prior to the first anniversary of the Effective Date",
        "six (6) months after the Effective Date, the parties meet; the term is five years from the Effective Date",
        # Not a whole number.
        "1.5 years from the Effective Date",
        # No start, no number, no length.
        "Agreement Term: 1 Year",
        "shall commence on the Effective Date and shall continue for an initial term of year",
        "The Agreement starts on the Effective Date and may be terminated on six (6) months notice.",
        "",
    ],
)
def test_no_date_is_better_than_a_wrong_one(text):
    assert end(text) is None


def test_the_start_date_must_be_the_one_the_term_names():
    # An unknown Effective Date is not taken from the date of the agreement.
    assert end("three (3) years from the Effective Date", effective=None) is None
    assert end("three (3) years from the date hereof", agreement=None) is None


def test_the_last_day_of_a_short_month():
    assert end("one (1) month from the Effective Date", effective=date(2023, 1, 31)) == date(2023, 2, 28)
    assert end("one (1) year from the Effective Date", effective=date(2024, 2, 29)) == date(2025, 2, 28)
