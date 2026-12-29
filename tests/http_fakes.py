"""A fake HTTP transport for the real SDK clients: no network, no cost."""

import json

import httpx2


def claude_reply(text: str = "", stop: str = "end_turn", tool: dict | None = None) -> dict:
    """An answer of the Messages API: text, or one tool call {name, input}."""
    answer = {"type": "tool_use", "id": "toolu_1", **tool} if tool else {"type": "text", "text": text}
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        # Thinking is on by default: the answer is not the first block.
        "content": [{"type": "thinking", "thinking": "", "signature": "s"}, answer],
        "stop_reason": "tool_use" if tool else stop,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 50,
            "output_tokens": 7,
            "cache_creation_input_tokens": 300,
            "cache_read_input_tokens": 2000,
        },
    }


class Server:
    """A fake API: the given answers in order, the last one again and again;
    an exception is raised instead. Keeps the bodies it was sent."""

    def __init__(self, *replies: dict | Exception, status: int = 200):
        self.replies, self.status = replies, status
        self.bodies: list[dict] = []
        self.http = httpx2.Client(transport=httpx2.MockTransport(self._answer))

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(json.loads(request.content))
        reply = self.replies[min(len(self.bodies), len(self.replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return httpx2.Response(self.status, json=reply)
