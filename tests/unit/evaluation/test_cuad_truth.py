"""Tests for reading CUAD answers as ground-truth facts (phase 3, Task 6).

master_clauses.csv has one row per contract and one column per field. The
evaluation turns a row and a graph into the same shape, a set of facts per
field, so they can be compared as sets.
"""

import pytest
from paths import VITAMIN_FIXTURE as FIXTURE

from contract_graphrag.evaluation.cuad_truth import cuad_parties, facts_for, truth_for
from contract_graphrag.graph_model.schema import ContractGraph

# The real Vitamin Shoppe row, only the columns the evaluation reads; every
# clause category not listed here is "No".
VITAMIN_ROW = {
    "Filename": "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT.pdf",
    "Parties-Answer": 'Excite, Inc. ("Excite"); Vitamin Shoppe Industries Inc. ("Client")',
    "Agreement Date-Answer": "9/23/98",
    "Effective Date-Answer": "9/23/98",
    "Expiration Date-Answer": "",
    "Governing Law-Answer": "California",
    "Anti-Assignment-Answer": "Yes",
    "Cap On Liability-Answer": "Yes",
    "Uncapped Liability-Answer": "Yes",
    "License Grant-Answer": "Yes",
    "Non-Compete-Answer": "No",
}


def test_truth_for_vitamin_row():
    truth = truth_for(VITAMIN_ROW)
    assert truth["parties"] == {"excite", "vitamin shoppe industries"}
    assert truth["agreement_date"] == {"1998-09-23"}
    assert truth["effective_date"] == {"1998-09-23"}
    assert truth["governing_law"] == {"California"}
    assert truth["clauses"] == {"Anti-Assignment", "Cap On Liability", "Uncapped Liability", "License Grant"}


def test_empty_answer_is_no_fact():
    assert truth_for(VITAMIN_ROW)["expiration_date"] == set()


def test_two_digit_years():
    row = {**VITAMIN_ROW, "Agreement Date-Answer": "1/1/04", "Effective Date-Answer": "12/15/99"}
    truth = truth_for(row)
    assert truth["agreement_date"] == {"2004-01-01"}
    assert truth["effective_date"] == {"1999-12-15"}


def test_party_with_two_aliases_and_trailing_comma():
    row = {**VITAMIN_ROW, "Parties-Answer": 'At Home Corporation ("Excite@Home" or "Excite"); Cardlytics, ("Supplier")'}
    assert truth_for(row)["parties"] == {"at home", "cardlytics"}


def test_real_cuad_party_answers():
    # Found in the first report: these answers were read wrong, so the party
    # scores were too low for reasons that were not the extraction's fault.
    cases = {
        # A parenthesis inside the name is kept; only defined terms ("...") go.
        'Premier Nutrition Company, LLC, ("Buyer" or "PNC"); Fonterra (USA) Inc., ("Supplier" or "Fonterra"); '
        '(each "Party", collectively "Parties")': {"premier nutrition", "fonterra usa"},
        # A ";" inside a defined term does not split the answer.
        'VerticalNet,Inc ("VNI"); Converge, Inc. ("VNE"; collectively with VNI, "VERT")': {"verticalnet", "converge"},
        # Curly quotes mark defined terms too.
        "Bank of America, N.A. (“Bank of America”); Cardlytics, Inc. (“Supplier”)": {
            "bank of america n a",
            "cardlytics",
        },
        # A defined term with no parenthesis at all.
        'Excite, Inc."Excite"; CyberShop "Client"': {"excite", "cybershop"},
        # "Party A, Party B ..." lists defined terms, not companies.
        'Beijing Baidu Netcom Science and Technology Co., Ltd. ("Party A"); China Online Housing (Hong Kong) Co., Ltd. '
        '("Party B"); Party A, Party B, Party C (individually a "Party")': {
            "beijing baidu netcom science and technology",
            "china online housing hong kong",
        },
    }
    for answer, expected in cases.items():
        assert truth_for({**VITAMIN_ROW, "Parties-Answer": answer})["parties"] == expected, answer


def test_ground_truth_graph_matches_its_cuad_row():
    # The hand-written graph of spec 4.6 was made from this row: same facts.
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    assert facts_for(graph) == truth_for(VITAMIN_ROW)


def test_a_date_that_does_not_exist_is_no_date():
    # One of the 510 rows of CUAD holds one: it must not stop the evaluation.
    assert truth_for({"Agreement Date-Answer": "31/31/2005"})["agreement_date"] == set()


# Real answers of the 70 new dev contracts (phase 18, Task 9): each one was
# read with a "party" that is no company.
@pytest.mark.parametrize(
    "answer, parties",
    [
        # Two defined terms together are the parties already named.
        ('SutroVax, Inc. ("SutroVax"); Sutro Biopharma, Inc. ("Sutro"); SutroVax and Sutro (each a “Party”)',
         {"sutrovax", "sutro biopharma"}),
        ('ChipMOS TECHNOLOGIES INC. ("ChipMOS"); Tsinghua Unigroup Ltd. ("Tsinghua Unigroup"); ChipMOS and Tsinghua '
         "Unigroup shall collectively be referred to as the “Parties”", {"chipmos technologies", "tsinghua unigroup"}),
        ('Otis Worldwide Corporation ("Otis"); each a "Party", and together, the "Parties"', {"otis worldwide"}),
        # Two companies in one segment are two parties.
        ('Dundee Securities Ltd.("Lead Agent"); Kes 7 Capital Inc. and Bloom Burton & Co. Ltd. (the "Agents")',
         {"dundee securities", "kes 7 capital", "bloom burton"}),
        # A name left blank is no name.
        ('Tribute Pharmaceuticals Inc. ("Corporation"); [] ("Agent"); [ * * * ] ("Provider")',
         {"tribute pharmaceuticals"}),
        # An alias without quotes, and words that are not part of the name.
        ('Geno Auriemma (Auriemma); Berkshire Bank (Berkshire)("Party" or "Parties")',
         {"geno auriemma", "berkshire bank"}),
        ('Qualigen, Inc. and its Affiliates ("Qualigen")', {"qualigen"}),
        # What must stay: an "and" and a parenthesis inside a name.
        ('Fonterra (USA) Inc. ("Fonterra"); Johnson and Johnson ("J&J")', {"fonterra usa", "johnson and johnson"}),
    ],
)  # fmt: skip
def test_only_companies_are_parties(answer, parties):
    assert cuad_parties(answer) == parties


def test_a_typo_of_cuad_is_not_corrected():
    # Fitting the key to what the model answered would only make the score better.
    assert cuad_parties('Slicon Smelters (Pty.), Ltd. ("SiliconPty")') == {"slicon smelters pty"}


def test_laws_are_split_and_a_canadian_province_needs_no_country():
    def law(answer):
        return truth_for({"Governing Law-Answer": answer})["governing_law"]

    assert law("Ontario, Canada") == law("Ontario") == {"Ontario"}
    assert law("British Columbia,Canada") == {"British Columbia"}
    assert law("Massachusetts; Netherlands") == {"Massachusetts", "Netherlands"}
