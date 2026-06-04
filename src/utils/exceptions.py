"""Application exception hierarchy.

Centralising exceptions in one module makes it easy to catch the right
granularity in callers and keeps the type relationships visible.
"""


class AutomationError(Exception):
    """Base class for all application-raised errors."""


class ConfigError(AutomationError):
    """Configuration is missing, malformed, or fails validation."""


class ValidationError(AutomationError):
    """An input or state failed a validation gate check."""


class HaltedError(AutomationError):
    """The engine is halted and is refusing to perform the requested action."""


class HeartbeatStaleError(AutomationError):
    """Heartbeat hasn't been updated within the configured threshold."""


class AlertDeliveryError(AutomationError):
    """An alert could not be delivered to its destination."""


class RetryableError(AutomationError):
    """A transient failure — retry policy may apply."""
