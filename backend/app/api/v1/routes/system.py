import json
from urllib.parse import urlsplit
from urllib.request import urlopen

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.dependencies import get_current_user

router = APIRouter(prefix="/system", tags=["system"])


class ModelSelectionUpdate(BaseModel):
    model: str = Field(min_length=1, max_length=120)


class ModelSelectionRead(BaseModel):
    active_model: str
    available_models: list[str]


def _installed_ollama_models(chat_url: str, active_model: str) -> list[str]:
    parsed = urlsplit(chat_url)
    tags_url = f"{parsed.scheme}://{parsed.netloc}/api/tags"
    models: list[str] = []
    try:
        with urlopen(tags_url, timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
        for item in payload.get("models", []):
            name = str(item.get("name", "")).strip()
            if name and name not in models:
                models.append(name)
    except Exception:
        pass
    if active_model and active_model not in models:
        models.insert(0, active_model)
    return models


@router.get("/models", response_model=ModelSelectionRead)
def list_models(
    request: Request,
    _user=Depends(get_current_user),
) -> ModelSelectionRead:
    provider = getattr(request.app.state, "ollama_provider", None)
    active_model = provider.model if provider is not None else "qwen2.5:3b"
    chat_url = provider.url if provider is not None else "http://127.0.0.1:11434/api/chat"
    return ModelSelectionRead(
        active_model=active_model,
        available_models=_installed_ollama_models(chat_url, active_model),
    )


@router.put("/models", response_model=ModelSelectionRead)
def set_active_model(
    body: ModelSelectionUpdate,
    request: Request,
    _user=Depends(get_current_user),
) -> ModelSelectionRead:
    provider = getattr(request.app.state, "ollama_provider", None)
    chosen = body.model.strip()
    if provider is not None:
        provider.model = chosen
        chat_url = provider.url
    else:
        chat_url = "http://127.0.0.1:11434/api/chat"
    return ModelSelectionRead(
        active_model=chosen,
        available_models=_installed_ollama_models(chat_url, chosen),
    )
