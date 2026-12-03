"""Turn chunk texts into embedding vectors with the OpenAI API.

An embedding is a list of numbers that stands for the meaning of a text:
texts with similar meaning get similar vectors, which is what vector search
in OpenArch compares. The same model and size must be used for the chunks
and for the questions, otherwise their vectors cannot be compared.
"""

from openai import OpenAI


def embed_texts(
    texts: list[str],
    client: OpenAI,
    model: str,
    dimensions: int,
    batch_size: int = 100,
) -> list[list[float]]:
    """Return one vector per text, in the same order as the texts.

    Texts are sent in batches of `batch_size` (one API call per batch).
    Raises ValueError if a vector does not have `dimensions` numbers, since
    the OpenArch index only accepts vectors of that size.
    """
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        # `dimensions` asks the model for shorter vectors than its default
        # (1536 for text-embedding-3-small); OpenArch's index is fixed at 1024.
        response = client.embeddings.create(model=model, input=batch, dimensions=dimensions)

        # Each result carries the position of its text in the batch; sorting
        # by it keeps the vectors aligned with the texts.
        for item in sorted(response.data, key=lambda d: d.index):
            if len(item.embedding) != dimensions:
                raise ValueError(
                    f"Expected vectors of {dimensions} numbers, got {len(item.embedding)}"
                )
            vectors.append(item.embedding)
    return vectors
