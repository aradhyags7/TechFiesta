"""Database error hierarchy."""


class DatabaseError(Exception):
    """Base error for persistence failures."""


class DuplicateRecordError(DatabaseError):
    """Raised when an identical record is inserted twice without idempotent handling."""


class ConflictError(DatabaseError):
    """Raised when a primary/unique key is reused with conflicting content."""


class NotFoundError(DatabaseError):
    """Raised when a required referenced record does not exist."""
