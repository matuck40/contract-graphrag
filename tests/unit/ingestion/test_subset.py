"""Tests for the selection of the CUAD contract subset."""

import pytest
from paths import CUAD_DIR

from contract_graphrag.ingestion.subset import list_keys, match_key, saved_files, select_subset

# The dataset is not in Git; skip these tests instead of failing on machines
# (such as CI) where it was not downloaded.
needs_cuad = pytest.mark.skipif(not CUAD_DIR.exists(), reason="CUAD dataset not downloaded")


@pytest.mark.parametrize(
    "in_table, in_folder",
    [
        ("MACY'S,INC_05_11_2020-EX-99.4.PDF", "MACY_S,INC_05_11_2020-EX-99.4.pdf"),
        ("LECLANCHE\u0301 S.A. - AGREEMENT.PDF", "LECLANCH\u00c9 S.A. - AGREEMENT.pdf"),
        ("KALLOINC_11_03_2011-EX-10.1.PDF'", "KALLOINC_11_03_2011-EX-10.1.PDF"),
    ],
)
def test_the_name_in_the_cuad_table_matches_its_pdf(in_table, in_folder):
    assert match_key(in_table) == match_key(in_folder)


def test_dev_is_the_first_30_and_the_70_new():
    assert list_keys("dev") == list_keys("dev_first") | list_keys("dev_new")
    assert len(list_keys("dev")) == 100


def test_a_command_sees_only_the_files_of_its_list(tmp_path):
    # Graphs of all lists sit in one folder; the 30 contracts of the golden
    # set must not be mixed with new ones by a glob.
    first, new = sorted(list_keys("dev_first"))[0], sorted(list_keys("dev_new"))[0]
    for name in (first, new, "not a contract of cuad"):
        (tmp_path / f"{name}.json").write_text("{}")
    assert [p.stem for p in saved_files(tmp_path, "dev_first")] == [first]
    assert [p.stem for p in saved_files(tmp_path, "dev")] == sorted([first, new])


@needs_cuad
def test_every_list_has_its_pdfs():
    assert [len(select_subset(CUAD_DIR, name)) for name in ("heldout", "dev_first", "dev_new", "reserve")] == [
        30,
        30,
        70,
        380,
    ]


@needs_cuad
def test_subset_has_the_seven_groups():
    pdfs = select_subset(CUAD_DIR)
    names = [p.name.upper() for p in pdfs]
    # 30 contracts, all existing PDF files.
    assert len(pdfs) == 30
    assert all(p.exists() and p.suffix.lower() == ".pdf" for p in pdfs)
    # The contract used as the reference in every phase is present.
    assert any("VITAMINSHOPPE" in n for n in names)
    # Spot-check one group: the four parts of the Cardlytics agreement.
    assert sum("CARDLYTICS" in n for n in names) == 4


@needs_cuad
def test_subset_is_sorted_and_unique():
    # Same order on every run, and no contract listed twice.
    pdfs = select_subset(CUAD_DIR)
    assert pdfs == sorted(set(pdfs))
