"""One structured call to an LLM: instructions and a text in, an object out.

What: StructuredLLM is the shape the extraction needs, and two classes have
it: OpenAILLM and ClaudeLLM. extraction_llm(settings) picks one from the
name of EXTRACTION_MODEL. Each keeps the count of the tokens it used.

Why one small interface: the two APIs differ in how a request is written,
how a refusal or a cut-off answer looks and how cached tokens are counted.
All of that stays here, so llm.py, extract.py and clause_check.py never ask
which provider is in use (phase 16, D2).
"""

from dataclasses import dataclass
from typing import Protocol

import anthropic
import openai
from pydantic import BaseModel, ValidationError

from contract_graphrag.config import Effort, Settings, provider


class ExtractionError(RuntimeError):
    """The LLM could not answer for one chunk or clause; the message names it."""


@dataclass
class TokenUsage:
    """Tokens by kind, because each kind has its own price."""

    calls: int = 0
    input_tokens: int = 0  # neither read from the cache nor written to it
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0

    def __str__(self) -> str:
        return (
            f"{self.calls} calls, {self.input_tokens} input + {self.cache_write_tokens} cache write + "
            f"{self.cache_read_tokens} cache read + {self.output_tokens} output tokens"
        )


class StructuredLLM(Protocol):
    @property
    def model(self) -> str: ...

    @property
    def usage(self) -> TokenUsage: ...

    def parse[T: BaseModel](self, *, instructions: str, text: str, shape: type[T], what: str) -> T:
        """The answer as a `shape` object. Raises ExtractionError, naming
        `what` (a chunk or a clause), if there is no complete, valid answer."""
        ...


class OpenAILLM:
    def __init__(self, client: openai.OpenAI, model: str):
        self._client = client
        self.model = model
        self.usage = TokenUsage()

    def parse[T: BaseModel](self, *, instructions: str, text: str, shape: type[T], what: str) -> T:
        try:
            response = self._client.responses.parse(
                model=self.model,
                instructions=instructions,
                input=text,
                text_format=shape,
                temperature=0,  # same input, same answer, as far as the API allows
            )
        except openai.OpenAIError as error:
            raise ExtractionError(f"{what}: API error: {error}") from error
        except ValidationError as error:
            # The SDK parses the answer with pydantic: a cut-off answer or an
            # impossible value (a date such as 1998-02-30) fails here.
            raise ExtractionError(f"{what}: the answer does not fit {shape.__name__}: {error}") from error
        self._count(response.usage)
        if response.output_parsed is None:
            raise ExtractionError(f"{what}: the model gave no parsed answer (refusal)")
        return response.output_parsed

    def _count(self, used) -> None:
        self.usage.calls += 1
        if used is not None:
            # OpenAI counts the cached tokens inside input_tokens: taken out.
            cached = used.input_tokens_details.cached_tokens
            self.usage.input_tokens += used.input_tokens - cached
            self.usage.cache_read_tokens += cached
            self.usage.output_tokens += used.output_tokens


class ClaudeLLM:
    def __init__(self, client: anthropic.Anthropic, model: str, *, effort: Effort, max_tokens: int):
        self._client = client
        self.model = model
        self._effort = effort
        self._max_tokens = max_tokens
        self.usage = TokenUsage()

    def parse[T: BaseModel](self, *, instructions: str, text: str, shape: type[T], what: str) -> T:
        try:
            # create, not the SDK's parse: parse reads the JSON before anyone
            # can look at stop_reason, and loses the token count if it fails.
            # No temperature: these models answer any value with a 400.
            response = self._client.messages.create(
                model=self.model,
                max_tokens=self._max_tokens,
                # The same instructions go with every chunk. Marked for the
                # cache, they are written once and then read at a tenth of the
                # price or less.
                system=[{"type": "text", "text": instructions, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": text}],
                output_config={
                    "effort": self._effort,
                    "format": {"type": "json_schema", "schema": anthropic.transform_schema(shape)},
                },
            )
        except anthropic.AnthropicError as error:
            raise ExtractionError(f"{what}: API error: {error}") from error
        self._count(response.usage)
        # Anything but end_turn is not the whole answer, even if it is valid
        # JSON: max_tokens cut it, or the model refused, or the shape failed.
        if response.stop_reason != "end_turn":
            reason = "refused (refusal)" if response.stop_reason == "refusal" else f"stopped at {response.stop_reason}"
            raise ExtractionError(f"{what}: the model {reason}, no complete answer")
        # Thinking blocks may come first: the answer is the text.
        answer = "".join(block.text for block in response.content if block.type == "text")
        try:
            return shape.model_validate_json(answer)
        except ValidationError as error:
            raise ExtractionError(f"{what}: the answer does not fit {shape.__name__}: {error}") from error

    def _count(self, used: anthropic.types.Usage) -> None:
        # Claude's input_tokens leaves out both kinds of cached tokens.
        self.usage.calls += 1
        self.usage.input_tokens += used.input_tokens
        self.usage.cache_write_tokens += used.cache_creation_input_tokens or 0
        self.usage.cache_read_tokens += used.cache_read_input_tokens or 0
        self.usage.output_tokens += used.output_tokens


def extraction_llm(settings: Settings) -> StructuredLLM:
    """The LLM of EXTRACTION_MODEL, ready to call."""
    model = settings.extraction_model
    if provider(model) == "openai":
        return OpenAILLM(openai.OpenAI(api_key=settings.openai_api_key.get_secret_value()), model)
    # The key goes in by hand: it is read from .env, which the SDK does not
    # read. None lets the SDK find an `ant auth login` sign-in by itself.
    key = settings.anthropic_api_key
    client = anthropic.Anthropic(api_key=key.get_secret_value() if key else None)
    return ClaudeLLM(client, model, effort=settings.llm_effort, max_tokens=settings.llm_max_tokens)
