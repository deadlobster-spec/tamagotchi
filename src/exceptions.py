"""
Custom exceptions for the Tamagotchi application.
"""


class TamagotchiError(Exception):
    """Base exception for Tamagotchi errors."""

    def __init__(
        self, message: str, code: str = "TAMAGOTCHI_ERROR", details: dict = None
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}

    def to_dict(self) -> dict:
        return {
            "error": self.code,
            "message": self.message,
            "details": self.details,
        }


class ValidationError(TamagotchiError):
    """Raised when input validation fails."""

    def __init__(self, message: str, field: str = None, details: dict = None):
        super().__init__(message, "VALIDATION_ERROR", details)
        self.field = field


class PetNotFoundError(TamagotchiError):
    """Raised when pet doesn't exist."""

    def __init__(self, pet_id: str):
        super().__init__(f"Pet {pet_id} not found", "PET_NOT_FOUND", {"pet_id": pet_id})


class PetDeadError(TamagotchiError):
    """Raised when attempting action on dead pet."""

    def __init__(self, pet_id: str, action: str):
        super().__init__(
            f"Cannot {action}: pet is dead",
            "PET_DEAD",
            {"pet_id": pet_id, "action": action},
        )


class PetNotSickError(TamagotchiError):
    """Raised when medicating a healthy pet."""

    def __init__(self, pet_id: str):
        super().__init__("Pet is not sick", "PET_NOT_SICK", {"pet_id": pet_id})


class ConcurrencyError(TamagotchiError):
    """Raised when optimistic locking fails."""

    def __init__(self, message: str = "Concurrent modification detected"):
        super().__init__(message, "CONCURRENCY_ERROR")


class InvalidActionError(TamagotchiError):
    """Raised when action is invalid for current state."""

    def __init__(self, message: str, action: str, state: str):
        super().__init__(message, "INVALID_ACTION", {"action": action, "state": state})
