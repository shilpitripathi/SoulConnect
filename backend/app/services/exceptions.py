"""Domain exceptions raised by the service layer."""


class ServiceError(Exception):
    """Base class for all business-logic service errors."""


class NotFoundError(ServiceError):
    """Raised when a resource does not exist or is not owned by the user."""


class ConflictError(ServiceError):
    """Raised when a uniqueness or state conflict occurs."""


class ConsentViolationError(ServiceError):
    """Raised when an operation violates user memory-consent rules."""


class ValidationError(ServiceError):
    """Raised when service-level input validation fails."""
