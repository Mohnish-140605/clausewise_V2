import ipaddress
import json
import math
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from pydantic import BaseModel


class OllamaProviderError(RuntimeError):
    """A local Ollama request failed or returned an invalid response."""


class OllamaStructuredLLMProvider:
    def __init__(
        self,
        *,
        url: str = "http://127.0.0.1:11434/api/chat",
        model: str = "qwen2.5:3b",
        timeout_seconds: float = 120,
    ) -> None:
        self.url = self._validate_local_url(url)
        if not model.strip():
            raise ValueError("The Ollama model name cannot be empty.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("The Ollama timeout must be a finite positive number.")
        self.model = model.strip()
        self.timeout_seconds = timeout_seconds
        self._request_lock = Lock()

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
    ) -> object:
        schema = response_model.model_json_schema()
        request_body = json.dumps(
            {
                "model": self.model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": user_prompt,
                    },
                ],
                "format": schema,
                "options": {"temperature": 0},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = Request(
            self.url,
            data=request_body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with self._request_lock:
                with urlopen(request, timeout=self.timeout_seconds) as response:
                    response_body = response.read()
        except HTTPError as exc:
            if exc.fp is not None:
                exc.close()
            raise OllamaProviderError(
                f"Ollama returned HTTP status {exc.code}."
            ) from exc
        except TimeoutError as exc:
            raise OllamaProviderError("The local Ollama request timed out.") from exc
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise OllamaProviderError(
                    "The local Ollama request timed out."
                ) from exc
            raise OllamaProviderError(
                "Could not connect to the configured local Ollama endpoint."
            ) from exc
        except OSError as exc:
            raise OllamaProviderError(
                "Could not connect to the configured local Ollama endpoint."
            ) from exc

        try:
            payload = json.loads(response_body)
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError) as exc:
            raise OllamaProviderError(
                "Ollama returned a response that was not valid JSON."
            ) from exc
        if not isinstance(payload, dict):
            raise OllamaProviderError("Ollama returned an unexpected response shape.")
        if "error" in payload:
            raise OllamaProviderError("Ollama reported a model or request error.")

        message = payload.get("message")
        if (
            not isinstance(message, dict)
            or message.get("role") != "assistant"
            or not isinstance(message.get("content"), str)
            or not message["content"].strip()
        ):
            raise OllamaProviderError(
                "Ollama response did not contain assistant message content."
            )
        return message["content"]

    @staticmethod
    def _validate_local_url(url: str) -> str:
        try:
            parsed = urlsplit(url)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError as exc:
            raise ValueError("OLLAMA_URL must be a valid local HTTP URL.") from exc

        is_localhost = hostname is not None and hostname.casefold() == "localhost"
        is_loopback_ip = False
        if hostname is not None:
            try:
                is_loopback_ip = ipaddress.ip_address(hostname).is_loopback
            except ValueError:
                pass

        if (
            parsed.scheme != "http"
            or not (is_localhost or is_loopback_ip)
            or parsed.path != "/api/chat"
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or (port is not None and not 1 <= port <= 65535)
        ):
            raise ValueError(
                "OLLAMA_URL must point to a local Ollama /api/chat endpoint."
            )
        return url
