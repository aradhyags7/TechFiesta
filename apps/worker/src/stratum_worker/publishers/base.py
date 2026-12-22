"""Publisher boundary for future approved worker events.

No event names, payload fields, or version numbers are defined here until
the shared event contract is approved under contracts/.
"""

from abc import ABC, abstractmethod
from typing import Any


class EventPublisher(ABC):
    """Replaceable boundary for publishing future approved worker events."""

    @abstractmethod
    def publish(self, event: Any) -> None:
        """Publish an approved event payload."""
