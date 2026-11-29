"""OpenRouter chat model configuration used by the pipeline agents."""

import os
from typing import Any

from dotenv import load_dotenv

try:
    from langchain_openrouter import ChatOpenRouter
except ImportError:  # Use the OpenAI-compatible endpoint if the optional package is absent.
    ChatOpenRouter = None

load_dotenv()


def get_llm() -> Any:
    model = os.getenv("SPEC2RTL_OPENROUTER_MODEL", "deepseek/deepseek-v4-flash")
    api_key = os.getenv("SPEC2RTL_OPENROUTER_KEY")
    if ChatOpenRouter is not None:
        return ChatOpenRouter(model=model, api_key=api_key)

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=model,
        api_key=api_key,
        base_url="https://openrouter.ai/api/v1",
    )
