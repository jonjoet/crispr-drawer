"""Domain exceptions with user-safe messages."""


class CrisprDrawerError(Exception):
    """Base class for expected application failures."""


class InputValidationError(CrisprDrawerError, ValueError):
    """An uploaded input violates a declared contract."""


class ManifestValidationError(CrisprDrawerError, ValueError):
    """A registry manifest is malformed or no longer matches its files."""


class PublicationError(CrisprDrawerError):
    """A complete scratch artifact set could not be published safely."""


class ToolExecutionError(CrisprDrawerError):
    """A pinned external tool failed or produced an incomplete result."""
