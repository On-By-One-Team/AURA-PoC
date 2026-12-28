"""Application errors. Every message is safe to show to the AI model (no secrets)."""


class AuraError(Exception):
    """Base class for all expected errors."""


class ConfigurationError(AuraError):
    """A setting is missing or invalid."""


class InvalidInputError(AuraError):
    """A tool argument failed validation (nothing was sent to the backend)."""


class NotFoundError(AuraError):
    """The requested plant, room or light does not exist."""


class AmbiguousMatchError(AuraError):
    """More than one light matches: the caller must ask the user which one."""


class BackendError(AuraError):
    """The KNX backend failed or is not reachable."""


class AuthenticationError(AuraError):
    """Login, token exchange or token refresh failed."""
