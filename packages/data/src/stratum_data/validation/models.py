"""Structured validation result models."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ValidationErrorDetail:
    """Single validation failure tied to a specific field."""

    field: str
    reason: str


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of validating a single record against a canonical schema."""

    errors: tuple[ValidationErrorDetail, ...] = field(default_factory=tuple)

    @property
    def is_valid(self) -> bool:
        """Return True when no validation errors were recorded."""
        return len(self.errors) == 0
