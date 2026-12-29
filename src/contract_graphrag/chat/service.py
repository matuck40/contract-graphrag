"""Answering one question: the thread lock, the agent, the source check.

No HTTP here except the exceptions it raises: the router only reads the
request and hands it over.
"""

import queue
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import copy_context

import anthropic
import openai
import structlog
from fastapi import HTTPException

from contract_graphrag.chat.agent.agent import AgentAnswer, AgentLimitError, OnStep, Step
from contract_graphrag.chat.agent.sources import check_sources, shown_answer
from contract_graphrag.chat.contract_names import Names, with_names
from contract_graphrag.chat.exceptions import AgentStopped, ConversationBusy
from contract_graphrag.chat.schemas import AnswerEvent, AskEvent, AskResponse, ErrorEvent, StepEvent
from contract_graphrag.exceptions import INTERNAL_ERROR, SERVICE_ERRORS, ServiceDown
from contract_graphrag.neo4j_db.exceptions import GraphQueryTimeout

log = structlog.get_logger(__name__)

# One question in one conversation: (question, thread_id, on_step) → the agent's answer.
Ask = Callable[[str, str, OnStep], AgentAnswer]


class BusyThreads:
    """Threads answering right now. Two runs on one thread would each save
    over the other's memory, so a second question waits for the first (409).
    One process only: several API workers would need a shared lock."""

    def __init__(self) -> None:
        self._busy: set[str] = set()
        self._changed = threading.Condition()  # a lock that can also wait for a change

    @contextmanager
    def hold(self, thread_id: str) -> Generator[None]:
        with self._changed:
            if thread_id in self._busy:
                raise ConversationBusy()
            self._busy.add(thread_id)
        try:
            yield
        finally:
            with self._changed:
                self._busy.discard(thread_id)
                self._changed.notify_all()

    def wait_all(self, timeout_s: float) -> bool:
        """Wait until no question is being answered; False if time runs out."""
        with self._changed:
            return self._changed.wait_for(lambda: not self._busy, timeout_s)


def answer_question(
    ask: Ask,
    busy: BusyThreads,
    names: Names,
    question: str,
    thread_id: str,
    on_step: OnStep = lambda step: None,
) -> AskResponse:
    """Run the agent on the thread, keep only the sources it can prove, and
    name the contract of each one."""
    # Every line written from here on, in this request, names the thread.
    structlog.contextvars.bind_contextvars(thread_id=thread_id)
    started = time.perf_counter()
    log.info("ask_received", question_chars=len(question))  # its length only: it may hold client data
    with busy.hold(thread_id):
        try:
            result = ask(question, thread_id, on_step)
        except (AgentLimitError, GraphQueryTimeout) as error:
            log.warning("agent_stopped", reason=str(error))
            raise AgentStopped(str(error)) from error
        except (openai.APITimeoutError, anthropic.APITimeoutError) as error:
            # Checked before SERVICE_ERRORS: both SDKs count a timeout as
            # a connection error, but it is the time limit (spec 6.5).
            log.warning("agent_stopped", reason="the language model did not answer in time")
            raise AgentStopped("the language model did not answer in time") from error
        except SERVICE_ERRORS as error:
            log.exception("service_down")
            raise ServiceDown() from error
        except Exception as error:
            # The 500 handler logs the traceback, but outside this thread it
            # cannot see thread_id: this line ties the thread to the failure.
            log.error("ask_failed", error=type(error).__name__)
            raise

    kept, dropped = check_sources(result.sources, result.tool_results)
    for reason in dropped:
        log.warning("source_dropped", reason=reason)
    log.info(
        "ask_answered",
        tool_calls=result.tool_calls,
        sources_kept=len(kept),
        sources_dropped=len(dropped),
        # The `request` line of a stream is written when it starts, not here.
        duration_ms=round((time.perf_counter() - started) * 1000),
    )
    sources = with_names(kept, names({s.doc_id for s in kept}))
    return AskResponse(answer=shown_answer(result.answer, result.sources, kept), sources=sources, thread_id=thread_id)


def stream_answer(ask: Ask, busy: BusyThreads, names: Names, question: str, thread_id: str) -> Generator[AskEvent]:
    """answer_question, with each step handed over as it happens. It runs in a
    thread of its own: if the reader leaves, the question still ends, is saved
    and frees its conversation."""
    events: queue.SimpleQueue[AskEvent] = queue.SimpleQueue()

    def tell(step: Step) -> None:
        events.put(StepEvent(tool=step.tool, input=step.input))

    def work() -> None:
        try:
            answer = answer_question(ask, busy, names, question, thread_id, tell)
            events.put(AnswerEvent(**answer.model_dump()))
        except HTTPException as error:
            events.put(ErrorEvent(status=error.status_code, detail=error.detail))
        except Exception:
            # The app's 500 handler cannot see this thread.
            log.exception("unexpected_error")
            events.put(ErrorEvent(status=500, detail=INTERNAL_ERROR))

    # A copy of the context: the log lines keep their request_id. A daemon
    # cannot hold the process at its end: the shutdown waits for it (main.py).
    threading.Thread(target=copy_context().run, args=(work,), daemon=True).start()
    while True:
        event = events.get()
        yield event
        if not isinstance(event, StepEvent):
            return
