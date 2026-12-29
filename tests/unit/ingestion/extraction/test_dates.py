"""Tests for the two start dates, read from the opening and the signatures."""

from datetime import date

from contract_graphrag.ingestion.extraction.dates import opening_and_signatures, with_dates
from contract_graphrag.ingestion.extraction.facts import ContractDates, ContractHeader

OPENING = {"id": "o", "text": "Endorsement Agreement, effective as of the date of the last signature. " + "x" * 5000}
BODY = {"id": "b", "text": "The parties signed a letter of intent in 2011."}
SIGNED = {"id": "s", "text": "IN WITNESS WHEREOF, the parties have signed."}
NAMES = {"id": "n", "text": "EXCITE, INC.\nBy: ________\nDate: 5/17/12"}
EXHIBIT = {"id": "e", "text": "Exhibit A: price list"}
CHUNKS = [OPENING, BODY, SIGNED, NAMES, EXHIBIT]
DAY = date(2012, 5, 17)


def result(agreement=None, a_quote=None, effective=None, e_quote=None, own=None):
    header = ContractHeader(
        title="T", contract_type=None, agreement_date=own, effective_date=own, parties=[], quote="T"
    )
    dates = ContractDates(
        agreement_date=agreement, agreement_quote=a_quote, effective_date=effective, effective_quote=e_quote
    )
    out = with_dates(header, dates, CHUNKS)
    return out.agreement_date, out.effective_date


def test_the_text_is_the_opening_and_the_signature_pages():
    assert [c["id"] for c in opening_and_signatures(CHUNKS)] == ["o", "s", "n"]
    # Only the last signature pages, and no chunk twice.
    pages = [{"id": f"s{i}", "text": f"By: ________ {i}"} for i in range(6)]
    assert [c["id"] for c in opening_and_signatures([OPENING, *pages])] == ["o", "s3", "s4", "s5"]
    assert [c["id"] for c in opening_and_signatures([NAMES])] == ["n"]


def test_a_date_by_the_signatures_is_found():
    assert result(DAY, "Date: 5/17/12") == (DAY, None)


def test_an_effective_date_given_by_reference_is_the_agreement_date():
    reference = "effective as of the date of the last signature"
    assert result(DAY, "Date: 5/17/12", DAY, reference) == (DAY, DAY)
    # The reference proves no other day.
    assert result(DAY, "Date: 5/17/12", date(2012, 6, 1), reference) == (DAY, None)


def test_the_agreement_date_is_not_copied_as_the_effective_date():
    assert result(DAY, "Date: 5/17/12", DAY, "Date: 5/17/12") == (DAY, None)


def test_a_date_without_proof_leaves_the_headers_own():
    own = date(2012, 5, 1)
    assert result(DAY, "Date: May 17, 2012", own=own) == (own, own)  # not in the text
    assert result(date(2010, 5, 17), "Date: 5/17/12", own=own) == (own, own)  # another year
    assert result(DAY, None, own=own) == (own, own)


def test_a_day_of_the_month_does_not_prove_a_year():
    text = "made as of December 12, 1998"
    chunks = [{"id": "o", "text": text}]
    own = date(1998, 12, 12)
    header = ContractHeader(
        title="T", contract_type=None, agreement_date=own, effective_date=None, parties=[], quote="T"
    )
    wrong = ContractDates(
        agreement_date=date(2012, 12, 12), agreement_quote=text, effective_date=None, effective_quote=None
    )
    assert with_dates(header, wrong, chunks).agreement_date == own


def test_a_year_in_two_digits_is_read_where_a_year_is_written():
    for text in ("Date: 5/17/12", "Date: 5-17-12", "Date: 5.17.12", "May '12", "May ’12", "17-May-12", "May 17, 12"):  # noqa: RUF001 (curly apostrophe)
        chunks = [{"id": "o", "text": text}]
        header = ContractHeader(
            title="T", contract_type=None, agreement_date=None, effective_date=None, parties=[], quote="T"
        )
        dates = ContractDates(agreement_date=DAY, agreement_quote=text, effective_date=None, effective_quote=None)
        assert with_dates(header, dates, chunks).agreement_date == DAY, text
