"""Tests for turning chunk texts into embedding vectors.

The real OpenAI client is replaced by a fake one with the same shape
(client.embeddings.create(...) -> response.data[i].embedding), so the tests
need no network, no API key and cost nothing.
"""

from types import SimpleNamespace

import pytest

from contract_graphrag.ingestion.embeddings import embed_texts

MODEL = "text-embedding-3-small"


class FakeEmbeddings:
    """Stands in for client.embeddings and records every call it receives."""

    def __init__(self, size: int):
        self.size = size  # length of the vectors it returns
        self.calls = []  # the keyword arguments of each call, in order

    def create(self, *, model, input, dimensions):
        self.calls.append({"model": model, "input": input, "dimensions": dimensions})
        # The texts are "text 0", "text 1", ...: each vector is filled with
        # its text's number, so the test can check that the order is kept.
        data = [
            SimpleNamespace(index=i, embedding=[float(text.split()[1])] * self.size)
            for i, text in enumerate(input)
        ]
        return SimpleNamespace(data=data)


def fake_client(size: int = 1024) -> SimpleNamespace:
    """A fake OpenAI client: only the `embeddings` attribute is needed."""
    return SimpleNamespace(embeddings=FakeEmbeddings(size))


def test_batches_and_keeps_order():
    texts = [f"text {i}" for i in range(250)]
    client = fake_client()

    vectors = embed_texts(texts, client=client, model=MODEL, dimensions=1024, batch_size=100)

    # 250 texts in batches of 100: three calls of 100, 100 and 50 texts.
    assert [len(c["input"]) for c in client.embeddings.calls] == [100, 100, 50]
    # One vector per text, in the same order as the texts.
    assert len(vectors) == 250
    assert [v[0] for v in vectors] == [float(i) for i in range(250)]


def test_passes_model_and_dimensions():
    client = fake_client()

    embed_texts([f"text {i}" for i in range(5)], client=client, model=MODEL, dimensions=1024)

    # Every call asks for the same model and for 1024-long vectors.
    for call in client.embeddings.calls:
        assert call["model"] == MODEL
        assert call["dimensions"] == 1024


def test_wrong_size_raises():
    # The API returns 1536-long vectors (its default) instead of 1024: the
    # OpenArch index would reject them, so stop before anything is uploaded.
    client = fake_client(size=1536)

    with pytest.raises(ValueError, match="1536"):
        embed_texts(["text 0"], client=client, model=MODEL, dimensions=1024)
