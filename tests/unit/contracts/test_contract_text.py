"""A contract put back together from its chunks, and a quote found in it."""

import pytest

from contract_graphrag.chunks import CHUNK_OVERLAP, chunk_id
from contract_graphrag.contracts.service import MissingChunk, find_passage, join_chunks
from contract_graphrag.ingestion.chunking import split_into_chunks

KEY = "EXCITE-SPONSORSHIP AGREEMENT"
LONG = " ".join(f"word{n}" for n in range(1200))  # cut in windows that repeat 300 characters
CONTRACT = f"1. FEES\nClient will pay\n  Excite a fee.\n2. TERM\n{LONG}\n3. LAW\nNew York law. Client will pay again."


def stored() -> dict[str, str]:
    """What OpenArch gives back: the chunks by id, in no useful order."""
    chunks = split_into_chunks(CONTRACT, contract_key=KEY)
    assert len(chunks) > 4
    return {c.id: c.text for c in reversed(chunks)}


def test_the_chunks_come_back_in_order_and_nothing_is_repeated():
    text = join_chunks(KEY, stored()).text
    assert text.split() == CONTRACT.split()


def test_a_missing_chunk_is_an_error_not_a_silent_gap():
    chunks = stored()
    del chunks[chunk_id(KEY, 1)]
    with pytest.raises(MissingChunk):
        join_chunks(KEY, chunks)


def test_no_chunks_is_an_error():
    with pytest.raises(MissingChunk):
        join_chunks(KEY, {})


def test_the_quote_is_found_whatever_its_spaces():
    contract = join_chunks(KEY, stored())
    passage = find_passage(contract, chunk_id(KEY, 0), "Client will pay Excite a fee.")
    assert passage is not None
    before, quote, after = passage
    assert before == "1. FEES\n"
    assert quote == "Client will pay\n  Excite a fee."  # as the contract writes it
    assert before + quote + after == contract.text


def test_the_quote_is_the_one_of_its_own_chunk():
    # "Client will pay" is in the first chunk and in the last one.
    chunks = stored()
    contract = join_chunks(KEY, chunks)
    passage = find_passage(contract, chunk_id(KEY, len(chunks) - 1), "Client will pay")
    assert passage is not None
    assert passage[2] == " again."


def test_a_quote_in_the_repeated_text_is_found_from_both_chunks():
    chunks = stored()
    contract = join_chunks(KEY, chunks)
    second = chunks[chunk_id(KEY, 2)]
    quote = second[10 : CHUNK_OVERLAP - 10]  # in the part dropped from the second chunk
    found = [find_passage(contract, chunk_id(KEY, n), quote) for n in (1, 2)]
    assert found[0] is not None
    assert found[0] == found[1]


@pytest.mark.parametrize(
    "chunk, quote",
    [
        (chunk_id(KEY, 0), "New York law."),  # in the contract, in another chunk
        (chunk_id(KEY, 0), "Client will pay (Excite) a fee."),  # not written so
        (chunk_id(KEY, 0), "   "),
        ("no-such-chunk", "New York law."),
    ],
)
def test_a_quote_that_is_not_there_is_not_found(chunk, quote):
    assert find_passage(join_chunks(KEY, stored()), chunk, quote) is None
