"""Explicit errors crossing the pipeline and HTTP boundary."""


class ConfigurationError(RuntimeError):
    """Configuration is missing or incompatible with the persisted index."""


class KnowledgeBaseError(RuntimeError):
    """The knowledge base is unavailable or has not been ingested."""


class ProviderError(RuntimeError):
    """The model provider could not supply a validated answer."""


class OutputValidationError(ProviderError):
    """A completed model call failed schema/grounding checks, not a network/service error."""
