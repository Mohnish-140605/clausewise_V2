import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
from uuid import uuid4

import pytest

from app.agents.ollama_provider import (
    OllamaProviderError,
    OllamaStructuredLLMProvider,
)
from app.agents.tender_llm import (
    LLMTenderAnalysisAgent,
    TenderInterpretationResponse,
)
from app.core.config import Settings
from app.main import create_app


def make_response(body: bytes) -> MagicMock:
    response = MagicMock()
    response.read.return_value = body
    response.__enter__.return_value = response
    return response


def test_ollama_sends_pydantic_schema_and_returns_assistant_content() -> None:
    response = make_response(
        json.dumps(
            {
                "message": {
                    "role": "assistant",
                    "content": '{"requirements": []}',
                }
            }
        ).encode()
    )
    provider = OllamaStructuredLLMProvider(
        model="qwen2.5:3b",
        timeout_seconds=45,
    )

    with patch("app.agents.ollama_provider.urlopen", return_value=response) as urlopen:
        content = provider.generate_structured(
            system_prompt="Use the schema.",
            user_prompt='{"pages": []}',
            response_model=TenderInterpretationResponse,
        )

    request = urlopen.call_args.args[0]
    request_payload = json.loads(request.data)
    assert request.full_url == "http://127.0.0.1:11434/api/chat"
    assert request.method == "POST"
    assert urlopen.call_args.kwargs == {"timeout": 45}
    assert request_payload["model"] == "qwen2.5:3b"
    assert request_payload["stream"] is False
    assert request_payload["format"] == TenderInterpretationResponse.model_json_schema()
    assert request_payload["options"] == {"temperature": 0}
    assert request_payload["messages"][0] == {
        "role": "system",
        "content": "Use the schema.",
    }
    assert request_payload["messages"][1]["content"] == '{"pages": []}'
    assert content == '{"requirements": []}'


def test_ollama_provider_serializes_requests_to_the_local_model() -> None:
    provider = OllamaStructuredLLMProvider()
    state_lock = Lock()
    active_requests = 0
    max_active_requests = 0

    def fake_urlopen(*args: object, **kwargs: object) -> MagicMock:
        nonlocal active_requests, max_active_requests
        with state_lock:
            active_requests += 1
            max_active_requests = max(max_active_requests, active_requests)
        try:
            time.sleep(0.03)
            return make_response(
                b'{"message":{"role":"assistant","content":"{}"}}'
            )
        finally:
            with state_lock:
                active_requests -= 1

    with patch("app.agents.ollama_provider.urlopen", side_effect=fake_urlopen):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(
                executor.map(
                    lambda _: provider.generate_structured(
                        system_prompt="system",
                        user_prompt="user",
                        response_model=TenderInterpretationResponse,
                    ),
                    range(2),
                )
            )

    assert results == ["{}", "{}"]
    assert max_active_requests == 1


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (URLError("connection refused"), "Could not connect"),
        (TimeoutError("timed out"), "timed out"),
        (URLError(TimeoutError("timed out")), "timed out"),
        (
            HTTPError(
                "http://127.0.0.1:11434/api/chat",
                503,
                "unavailable",
                hdrs=None,
                fp=None,
            ),
            "HTTP status 503",
        ),
    ],
)
def test_ollama_connection_and_http_failures_are_reported_safely(
    failure: Exception,
    message: str,
) -> None:
    provider = OllamaStructuredLLMProvider()
    with patch("app.agents.ollama_provider.urlopen", side_effect=failure):
        with pytest.raises(OllamaProviderError, match=message):
            provider.generate_structured(
                system_prompt="system",
                user_prompt="user",
                response_model=TenderInterpretationResponse,
            )


@pytest.mark.parametrize(
    "response_body",
    [
        b"not-json",
        b"\xff",
        b"[]",
        b'{"error":"model not found"}',
        b'{"message":{"role":"user","content":"{}"}}',
        b'{"message":{"role":"assistant","content":""}}',
    ],
)
def test_ollama_rejects_malformed_or_unexpected_responses(response_body: bytes) -> None:
    provider = OllamaStructuredLLMProvider()
    with patch(
        "app.agents.ollama_provider.urlopen",
        return_value=make_response(response_body),
    ):
        with pytest.raises(OllamaProviderError):
            provider.generate_structured(
                system_prompt="system",
                user_prompt="user",
                response_model=TenderInterpretationResponse,
            )


def test_nonlocal_ollama_urls_are_rejected() -> None:
    with pytest.raises(ValueError, match="local Ollama"):
        OllamaStructuredLLMProvider(url="https://api.example.com/api/chat")


@pytest.mark.parametrize("timeout_seconds", [0, -1, float("inf"), float("nan")])
def test_invalid_ollama_timeouts_are_rejected(timeout_seconds: float) -> None:
    with pytest.raises(ValueError, match="finite positive"):
        OllamaStructuredLLMProvider(timeout_seconds=timeout_seconds)


def test_explicit_settings_enable_ollama_without_changing_default() -> None:
    default_app = create_app(app_settings=Settings(_env_file=None))
    assert default_app.state.tender_analysis_agent is None

    ollama_app = create_app(
        app_settings=Settings(
            _env_file=None,
            tender_llm_provider="ollama",
            ollama_model="qwen2.5:3b",
        )
    )
    agent = ollama_app.state.tender_analysis_agent
    assert isinstance(agent, LLMTenderAnalysisAgent)
    assert isinstance(agent.provider, OllamaStructuredLLMProvider)


def test_ollama_content_still_uses_existing_pydantic_response_validation() -> None:
    response = make_response(
        json.dumps(
            {
                "message": {
                    "role": "assistant",
                    "content": "not valid requirement JSON",
                }
            }
        ).encode()
    )
    provider = OllamaStructuredLLMProvider()
    with patch("app.agents.ollama_provider.urlopen", return_value=response):
        with pytest.raises(ValueError, match="required tender interpretation schema"):
            LLMTenderAnalysisAgent(provider).analyze(
                ["minimum turnover of INR 50 lakh"],
                source_document_id=uuid4(),
            )
