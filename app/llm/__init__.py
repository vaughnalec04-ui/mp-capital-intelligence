"""Small provider-neutral boundary for optional, grounded model assistance."""

from .config import LLMConfig
from .providers import ModelFailure, ModelResult, StructuredProvider

__all__ = ["LLMConfig", "ModelFailure", "ModelResult", "StructuredProvider"]
