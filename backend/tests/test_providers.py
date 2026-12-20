"""Provider adapters against mocked HTTP: verifies the exact request each SDK sends and how
responses (success, refusal, truncation) are mapped. No API keys or network needed."""

import json

import anthropic
import httpx2
import openai
import pytest

from redline.llm.anthropic_provider import AnthropicProvider
from redline.llm.base import ProviderRefusal, ProviderTruncated
from redline.llm.openai_provider import OpenAIProvider

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}


def anthropic_client(stop_reason="end_turn", text='{"ok": true}', seen=None):
    def handler(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        body = json.loads(request.content)
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "text", "text": text}], "stop_reason": stop_reason, "stop_sequence": None,
            "stop_details": {"type": "refusal", "category": "cyber", "explanation": "x"} if stop_reason == "refusal" else None,
            "usage": {"input_tokens": 1200, "output_tokens": 300, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
        })

    return anthropic.Anthropic(api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(handler)), max_retries=0)


def test_anthropic_request_shape_and_cost():
    seen = []
    p = AnthropicProvider("claude-opus-5-5", client=anthropic_client(seen=seen))
    res = p.complete_json(system="sys", user="hi", schema=SCHEMA, schema_name="X", max_tokens=1000)
    body = json.loads(seen[0].content)
    assert body["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}}
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in seen[0].headers.get("anthropic-beta", "")
    assert "temperature" not in body and "thinking" not in body
    assert res.text == '{"ok": true}' and res.input_tokens == 1200
    assert res.cost_usd == pytest.approx((1200 * 4 + 300 * 20) / 1e6)


def test_anthropic_haiku_has_no_fallback_param():
    seen = []
    AnthropicProvider("claude-haiku-5-5", effort="low", client=anthropic_client(seen=seen)).complete_json(
        system="s", user="u", schema=SCHEMA, schema_name="X", max_tokens=100)
    body = json.loads(seen[0].content)
    assert "fallbacks" not in body and body["output_config"]["effort"] == "low"


def test_anthropic_refusal_and_truncation_are_typed():
    with pytest.raises(ProviderRefusal):
        AnthropicProvider("claude-opus-5-5", client=anthropic_client("refusal")).complete_json(
            system="s", user="u", schema=SCHEMA, schema_name="X", max_tokens=100)
    with pytest.raises(ProviderTruncated):
        AnthropicProvider("claude-opus-5-5", client=anthropic_client("max_tokens")).complete_json(
            system="s", user="u", schema=SCHEMA, schema_name="X", max_tokens=100)


def openai_client(finish="stop", refusal=None, seen=None):
    def handler(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        return httpx2.Response(200, json={
            "id": "c1", "object": "chat.completion", "created": 0, "model": "gpt-5-mini",
            "choices": [{"index": 0, "finish_reason": finish,
                         "message": {"role": "assistant", "content": None if refusal else '{"ok": true}', "refusal": refusal}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100},
        })

    return openai.OpenAI(api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(handler)), max_retries=0)


def test_openai_request_shape():
    seen = []
    res = OpenAIProvider("gpt-5-mini", client=openai_client(seen=seen)).complete_json(
        system="sys", user="hi", schema=SCHEMA, schema_name="X", max_tokens=500)
    body = json.loads(seen[0].content)
    assert body["response_format"]["json_schema"] == {"name": "X", "schema": SCHEMA, "strict": True}
    assert body["max_completion_tokens"] == 500 and body["messages"][0]["role"] == "system"
    assert res.text == '{"ok": true}' and res.output_tokens == 100


def test_openai_refusal_and_truncation_are_typed():
    with pytest.raises(ProviderRefusal):
        OpenAIProvider("gpt-5-mini", client=openai_client(refusal="no")).complete_json(
            system="s", user="u", schema=SCHEMA, schema_name="X", max_tokens=100)
    with pytest.raises(ProviderTruncated):
        OpenAIProvider("gpt-5-mini", client=openai_client(finish="length")).complete_json(
            system="s", user="u", schema=SCHEMA, schema_name="X", max_tokens=100)
