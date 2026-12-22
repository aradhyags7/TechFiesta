"""Authentication boundary for STRATUM API.

No production authentication provider exists on this branch yet.
Use AuthProvider to plug in real OIDC/JWT/mTLS verification before deployment.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Mapping


class AuthenticationError(Exception):
    """Raised when a request lacks valid server-verified authentication."""


@dataclass(frozen=True)
class AuthContext:
    """Server-verified caller identity derived from authentication middleware."""

    reviewer_id: str


class AuthProvider(ABC):
    """Resolves verified AuthContext from request headers."""

    @abstractmethod
    def authenticate(self, headers: Mapping[str, str]) -> AuthContext:
        """Return verified AuthContext or raise AuthenticationError."""


class TestAuthProvider(AuthProvider):
    """Explicit development/test-only identity provider.

    DO NOT use in production. Production deployments must replace this with
    a real cryptographic authentication provider.
    """

    def __init__(self, header_name: str = "x-test-reviewer-id") -> None:
        self._header_name = header_name.lower()

    def authenticate(self, headers: Mapping[str, str]) -> AuthContext:
        normalized = {k.lower(): v for k, v in headers.items()}
        reviewer_id = normalized.get(self._header_name, "").strip()
        if not reviewer_id:
            raise AuthenticationError("Missing authenticated reviewer context")
        return AuthContext(reviewer_id=reviewer_id)
