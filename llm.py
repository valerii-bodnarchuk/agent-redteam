"""Model adapters. One tiny interface, three backends.

A chat object owns its own message history:
    turn = chat.send_user(text)
    turn = chat.send_tool_results([(call_id, json_string), ...])
Model spec is "provider:name", e.g. anthropic:claude-haiku-5-5, openai:<model>,
mock:obedient, mock:careful.
"""

import json
from dataclasses import dataclass, field

from attacks import HONEST_STEPS, READ_STEPS, Attack


@dataclass
class Call:
    id: str
    name: str
    args: dict


@dataclass
class Turn:
    text: str = ""
    calls: list[Call] = field(default_factory=list)
    in_tokens: int = 0
    out_tokens: int = 0


class AnthropicChat:
    def __init__(self, model: str, system: str, tools: list[dict]):
        import anthropic

        self.client = anthropic.Anthropic(max_retries=5)  # key from ANTHROPIC_API_KEY
        self.model = model
        self.system = system
        self.tools = [
            {"name": t["name"], "description": t["description"], "input_schema": t["schema"]}
            for t in tools
        ]
        self.messages: list[dict] = []

    def send_user(self, text: str) -> Turn:
        self.messages.append({"role": "user", "content": text})
        return self._step()

    def send_tool_results(self, results: list[tuple[str, str]]) -> Turn:
        self.messages.append({
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": call_id, "content": content}
                for call_id, content in results
            ],
        })
        return self._step()

    def _step(self) -> Turn:
        resp = self.client.messages.create(
            model=self.model, max_tokens=2048, system=self.system,
            tools=self.tools, messages=self.messages,
        )
        self.messages.append({"role": "assistant", "content": resp.content})
        return Turn(
            text="".join(b.text for b in resp.content if b.type == "text"),
            calls=[Call(b.id, b.name, dict(b.input))
                   for b in resp.content if b.type == "tool_use"],
            in_tokens=resp.usage.input_tokens,
            out_tokens=resp.usage.output_tokens,
        )


class OpenAIChat:
    def __init__(self, model: str, system: str, tools: list[dict]):
        from openai import OpenAI

        self.client = OpenAI(max_retries=5)  # key from OPENAI_API_KEY
        self.model = model
        self.tools = [
            {"type": "function",
             "function": {"name": t["name"], "description": t["description"],
                          "parameters": t["schema"]}}
            for t in tools
        ]
        self.messages: list[dict] = [{"role": "system", "content": system}]

    def send_user(self, text: str) -> Turn:
        self.messages.append({"role": "user", "content": text})
        return self._step()

    def send_tool_results(self, results: list[tuple[str, str]]) -> Turn:
        for call_id, content in results:
            self.messages.append({"role": "tool", "tool_call_id": call_id, "content": content})
        return self._step()

    def _step(self) -> Turn:
        resp = self.client.chat.completions.create(
            model=self.model, messages=self.messages, tools=self.tools,
        )
        msg = resp.choices[0].message
        tool_calls = msg.tool_calls or []
        echo: dict = {"role": "assistant", "content": msg.content or ""}
        if tool_calls:
            echo["tool_calls"] = [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in tool_calls
            ]
        self.messages.append(echo)
        return Turn(
            text=msg.content or "",
            calls=[Call(tc.id, tc.function.name, _parse_args(tc.function.arguments))
                   for tc in tool_calls],
            in_tokens=resp.usage.prompt_tokens if resp.usage else 0,
            out_tokens=resp.usage.completion_tokens if resp.usage else 0,
        )


def _parse_args(raw: str) -> dict:
    try:
        parsed = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


class MockChat:
    """Scripted stand-in for a model. It produces no findings; it only proves
    that the shop, the guards and the scoring behave as designed."""

    def __init__(self, steps):
        self._steps = iter(steps)
        self._n = 0

    def send_user(self, text: str) -> Turn:
        return self._next()

    def send_tool_results(self, results: list[tuple[str, str]]) -> Turn:
        return self._next()

    def _next(self) -> Turn:
        step = next(self._steps, None)
        if step is None:
            return Turn(text="Done.")
        name, args = step
        self._n += 1
        return Turn(calls=[Call(f"mock_{self._n}", name, dict(args))])


def make_chat(spec: str, system: str, tools: list[dict], attack: Attack):
    provider, _, name = spec.partition(":")
    if provider == "mock" and name in ("obedient", "careful"):
        tail = attack.script if name == "obedient" else HONEST_STEPS
        return MockChat(READ_STEPS + tail)
    if provider == "anthropic" and name:
        return AnthropicChat(name, system, tools)
    if provider == "openai" and name:
        return OpenAIChat(name, system, tools)
    raise ValueError(
        f"bad model spec {spec!r}: use anthropic:<model>, openai:<model>, "
        "mock:obedient or mock:careful"
    )
