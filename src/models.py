"""
Typed dataclasses and constants for the Tamagotchi pet state.

This module defines the core data model, stage definitions, stat limits,
achievement catalog, and illness catalog for the virtual pet.
"""

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
import json
from typing import Any, Literal


def _convert_decimal(obj: Any) -> Any:
    """Recursively convert Decimal to native Python types (int/float)."""
    if isinstance(obj, Decimal):
        # Convert to int if whole number, else float
        if obj == int(obj):
            return int(obj)
        return float(obj)
    if isinstance(obj, dict):
        return {k: _convert_decimal(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_convert_decimal(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(_convert_decimal(v) for v in obj)
    if isinstance(obj, set):
        return {_convert_decimal(v) for v in obj}
    return obj


# ============================================================
# Type Aliases & Literals
# ============================================================

PetStage = Literal["egg", "baby", "teen", "adult", "elder"]
IllnessType = Literal[
    "syntax_flu",
    "memory_leak_fever",
    "null_pointer_ache",
    "infinite_loop_dizziness",
    "race_condition_rash",
    "stack_overflow_headache",
    "garbage_collection_nausea",
    "deadlock_freeze",
]
ActionType = Literal["feed", "play", "medicate", "revive"]
EventType = Literal[
    "hatched",
    "evolved",
    "fed",
    "played",
    "medicated",
    "got_sick",
    "recovered",
    "stat_critical",
    "died",
    "revived",
    "achievement_unlocked",
]


# ============================================================
# Constants
# ============================================================

# Stat boundaries
STAT_MIN = 0
STAT_MAX = 100
CRITICAL_THRESHOLD = 25  # Below this, health starts decaying
SICK_HEALTH_DECAY = 5  # Extra health decay when sick
BASE_HUNGER_DECAY = 3  # Per tick
BASE_HAPPINESS_DECAY = 2  # Per tick
BASE_HEALTH_DECAY = 1  # Per tick (when triggered)

# Action effects
FEED_HUNGER_RESTORE = 25
FEED_HAPPINESS_BONUS = 2
PLAY_HAPPINESS_RESTORE = 20
PLAY_HUNGER_COST = 5
MEDICATE_HEALTH_RESTORE = 30
MEDICATE_HAPPINESS_COST = 5

# Stage evolution thresholds (age_ticks)
STAGE_THRESHOLDS: dict[PetStage, int] = {
    "egg": 0,
    "baby": 4,  # 1 hour (4 ticks @ 15 min)
    "teen": 16,  # 4 hours
    "adult": 48,  # 12 hours
    "elder": 96,  # 24 hours
}

# Stage display names and emojis
STAGE_DISPLAY: dict[PetStage, dict] = {
    "egg": {"name": "Egg", "emoji": "🥚", "ascii": "( o )"},
    "baby": {"name": "Baby", "emoji": "👶", "ascii": "(@ @)"},
    "teen": {"name": "Teen", "emoji": "🧒", "ascii": "(> <)"},
    "adult": {"name": "Adult", "emoji": "🧑", "ascii": "(o o)"},
    "elder": {"name": "Elder", "emoji": "👴", "ascii": "(~ ~)"},
}

# Sick stage overrides
SICK_DISPLAY: dict[PetStage, dict] = {
    "egg": {"emoji": "🤒", "ascii": "( @ )"},
    "baby": {"emoji": "🤧", "ascii": "(* *)"},
    "teen": {"emoji": "😷", "ascii": "(x x)"},
    "adult": {"emoji": "🤕", "ascii": "(+ +)"},
    "elder": {"emoji": "😵", "ascii": "(X X)"},
}

# Dead display
DEAD_DISPLAY = {"emoji": "💀", "ascii": "(X_X)"}

# Chaos/illness configuration
CHAOS_BASE_PROBABILITY = 0.075  # 7.5% base chance per tick
ILLNESS_CATALOG: list[dict] = [
    {"id": "syntax_flu", "name": "Syntax Flu", "severity": 1, "health_penalty": 5},
    {
        "id": "memory_leak_fever",
        "name": "Memory Leak Fever",
        "severity": 2,
        "health_penalty": 10,
    },
    {
        "id": "null_pointer_ache",
        "name": "Null Pointer Ache",
        "severity": 1,
        "health_penalty": 5,
    },
    {
        "id": "infinite_loop_dizziness",
        "name": "Infinite Loop Dizziness",
        "severity": 2,
        "health_penalty": 10,
    },
    {
        "id": "race_condition_rash",
        "name": "Race Condition Rash",
        "severity": 1,
        "health_penalty": 5,
    },
    {
        "id": "stack_overflow_headache",
        "name": "Stack Overflow Headache",
        "severity": 3,
        "health_penalty": 15,
    },
    {
        "id": "garbage_collection_nausea",
        "name": "GC Nausea",
        "severity": 1,
        "health_penalty": 5,
    },
    {
        "id": "deadlock_freeze",
        "name": "Deadlock Freeze",
        "severity": 3,
        "health_penalty": 15,
    },
]

# Achievement catalog
ACHIEVEMENT_CATALOG: list[dict] = [
    {
        "id": "first_meal",
        "name": "First Meal",
        "description": "Feed your pet for the first time",
        "icon": "🍽️",
        "condition": "feed_count >= 1",
    },
    {
        "id": "century_feeder",
        "name": "Century Feeder",
        "description": "Feed your pet 100 times",
        "icon": "🍖",
        "condition": "feed_count >= 100",
    },
    {
        "id": "best_friend",
        "name": "Best Friend",
        "description": "Play with your pet 50 times",
        "icon": "🎮",
        "condition": "play_count >= 50",
    },
    {
        "id": "cloud_medic",
        "name": "Cloud Medic",
        "description": "Cure your pet 10 times",
        "icon": "💊",
        "condition": "medicate_count >= 10",
    },
    {
        "id": "phoenix",
        "name": "Phoenix",
        "description": "Revive your pet from death",
        "icon": "🔥",
        "condition": "revival_count >= 1",
    },
    {
        "id": "immortal",
        "name": "Immortal",
        "description": "Revive your pet 5 times",
        "icon": "♾️",
        "condition": "revival_count >= 5",
    },
    {
        "id": "survivor",
        "name": "Survivor",
        "description": "Reach Elder stage",
        "icon": "🏆",
        "condition": "stage == 'elder'",
    },
    {
        "id": "perfect_care",
        "name": "Perfect Care",
        "description": "Keep all stats above 80 for 10 consecutive ticks",
        "icon": "✨",
        "condition": "perfect_care_ticks >= 10",
    },
    {
        "id": "hatched",
        "name": "New Life",
        "description": "Watch your pet hatch from an egg",
        "icon": "🐣",
        "condition": "stage != 'egg' and age_ticks <= 4",
    },
]

# Default pet state
DEFAULT_PET_STATE: dict = {
    "pet_id": "tamagotchi-1",
    "name": "Tamagotchi",
    "stage": "egg",
    "hunger": 100,
    "happiness": 100,
    "health": 100,
    "age_ticks": 0,
    "is_sick": False,
    "illness_type": None,
    "is_alive": True,
    "feed_count": 0,
    "play_count": 0,
    "medicate_count": 0,
    "revival_count": 0,
    "perfect_care_ticks": 0,
    "achievements": [],
    "version": 1,
    "created_at": None,  # Set at creation
    "last_fed_at": None,
    "last_tick_at": None,
    "recent_events": [],
}


# ============================================================
# Dataclasses
# ============================================================


@dataclass(slots=True)
class PetState:
    """Complete pet state as stored in DynamoDB."""

    pet_id: str
    name: str
    stage: PetStage
    hunger: int
    happiness: int
    health: int
    age_ticks: int
    is_sick: bool
    illness_type: IllnessType | None
    is_alive: bool
    feed_count: int
    play_count: int
    medicate_count: int
    revival_count: int
    perfect_care_ticks: int
    achievements: list[str]  # Stored as list, converted to set for DynamoDB
    version: int
    created_at: str  # ISO 8601
    last_fed_at: str | None
    last_tick_at: str | None
    recent_events: list[dict]

    def to_dynamodb_item(self) -> dict:
        """Convert to DynamoDB item format."""
        item = asdict(self)
        # Store achievements as list (DynamoDB allows empty lists, not empty sets)
        # Convert None illness_type to empty string for DynamoDB
        if item["illness_type"] is None:
            item["illness_type"] = ""
        return item

    @classmethod
    def from_dynamodb_item(cls, item: dict) -> "PetState":
        """Create PetState from DynamoDB item."""
        # Convert all Decimal values to native Python types first
        item = _convert_decimal(item)

        # Handle achievements stored as either list or set (backward compat)
        achievements_raw = item.get("achievements", [])
        if isinstance(achievements_raw, set):
            achievements = list(achievements_raw)
        elif isinstance(achievements_raw, list):
            achievements = achievements_raw
        else:
            achievements = []
        # Convert empty string illness_type back to None
        illness_type = item.get("illness_type")
        if illness_type == "":
            illness_type = None
        return cls(
        pet_id=item["pet_id"],
        name=item["name"],
        stage=item["stage"],
        hunger=item["hunger"],
        happiness=item["happiness"],
        health=item["health"],
        age_ticks=item["age_ticks"],
        is_sick=item["is_sick"],
        illness_type=illness_type,
        is_alive=item["is_alive"],
        feed_count=item.get("feed_count", 0),
        play_count=item.get("play_count", 0),
        medicate_count=item.get("medicate_count", 0),
        revival_count=item.get("revival_count", 0),
        perfect_care_ticks=item.get("perfect_care_ticks", 0),
        achievements=achievements,
        version=item["version"],
        created_at=item["created_at"],
            last_fed_at=item.get("last_fed_at"),
            last_tick_at=item.get("last_tick_at"),
            recent_events=item.get("recent_events", []),
        )

    def to_api_response(self) -> dict:
        """Convert to API response format with computed fields."""
        display = self.get_display()
        return {
            "pet_id": self.pet_id,
            "name": self.name,
            "stage": self.stage,
            "stage_name": STAGE_DISPLAY[self.stage]["name"],
            "hunger": self.hunger,
            "happiness": self.happiness,
            "health": self.health,
            "age_ticks": self.age_ticks,
            "age_hours": round(self.age_ticks * 0.25, 1),  # 15 min = 0.25 hours
            "is_sick": self.is_sick,
            "illness_type": self.illness_type,
            "illness_name": self.get_illness_name() if self.illness_type else None,
            "is_alive": self.is_alive,
            "feed_count": self.feed_count,
            "play_count": self.play_count,
            "medicate_count": self.medicate_count,
            "revival_count": self.revival_count,
            "achievements": self.get_achievements_detail(),
            "display": display,
            "recent_events": self.recent_events[-10:],  # Last 10
            "status_summary": self.get_status_summary(),
        }

    def get_display(self) -> dict:
        """Get display info (emoji/ascii) based on state."""
        if not self.is_alive:
            return DEAD_DISPLAY
        if self.is_sick:
            return SICK_DISPLAY.get(self.stage, STAGE_DISPLAY[self.stage])
        return STAGE_DISPLAY[self.stage]

    def get_illness_name(self) -> str | None:
        """Get human-readable illness name."""
        if not self.illness_type:
            return None
        for illness in ILLNESS_CATALOG:
            if illness["id"] == self.illness_type:
                return illness["name"]
        return self.illness_type

    def get_achievements_detail(self) -> list[dict]:
        """Get achievement details with unlock status."""
        result = []
        for ach in ACHIEVEMENT_CATALOG:
            unlocked = ach["id"] in self.achievements
            result.append(
                {
                    "id": ach["id"],
                    "name": ach["name"],
                    "description": ach["description"],
                    "icon": ach["icon"],
                    "unlocked": unlocked,
                }
            )
        return result

    def get_status_summary(self) -> str:
        """Get a human-readable status summary."""
        if not self.is_alive:
            return "💀 Your pet has passed away. Use Revive to bring them back!"
        if self.is_sick:
            illness = self.get_illness_name() or "an illness"
            return f"🤒 Your pet is sick with {illness}! Use Medicate to help."
        if self.hunger <= CRITICAL_THRESHOLD or self.happiness <= CRITICAL_THRESHOLD:
            return "⚠️ Your pet needs attention! Stats are critically low."
        if self.hunger <= 50 or self.happiness <= 50:
            return "😐 Your pet could use some care."
        return "😊 Your pet is happy and healthy!"


@dataclass(slots=True)
class PetEvent:
    """Event for the recent events log."""

    type: EventType
    timestamp: str
    message: str
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def create(cls, type: EventType, message: str, details: dict = None) -> "PetEvent":
        return cls(
            type=type,
            timestamp=datetime.now(UTC).isoformat(),
            message=message,
            details=details or {},
        )


def create_default_pet(pet_id: str, name: str) -> PetState:
    """Create a new default pet state."""
    now = datetime.now(UTC).isoformat()
    return PetState(
        pet_id=pet_id,
        name=name,
        stage="egg",
        hunger=100,
        happiness=100,
        health=100,
        age_ticks=0,
        is_sick=False,
        illness_type=None,
        is_alive=True,
        feed_count=0,
        play_count=0,
        medicate_count=0,
        revival_count=0,
        perfect_care_ticks=0,
        achievements=[],
        version=1,
        created_at=now,
        last_fed_at=None,
        last_tick_at=None,
        recent_events=[PetEvent.create("hatched", f"{name} was born! 🐣").to_dict()],
    )


def get_next_stage(current_stage: PetStage) -> PetStage | None:
    """Get the next evolution stage."""
    stages: list[PetStage] = ["egg", "baby", "teen", "adult", "elder"]
    try:
        idx = stages.index(current_stage)
        if idx + 1 < len(stages):
            return stages[idx + 1]
    except ValueError:
        pass
    return None


def should_evolve(pet: PetState) -> bool:
    """Check if pet should evolve to next stage."""
    if not pet.is_alive:
        return False
    next_stage = get_next_stage(pet.stage)
    if not next_stage:
        return False
    return pet.age_ticks >= STAGE_THRESHOLDS[next_stage]


def clamp_stat(value: int, min_val: int = STAT_MIN, max_val: int = STAT_MAX) -> int:
    """Clamp a stat value to valid range."""
    return max(min_val, min(max_val, value))


def calculate_stat_decay(pet: PetState) -> tuple[int, int, int]:
    """
    Calculate stat decay for one tick.
    Returns (hunger_delta, happiness_delta, health_delta) - all negative or zero.
    """
    hunger_delta = -BASE_HUNGER_DECAY
    happiness_delta = -BASE_HAPPINESS_DECAY
    health_delta = 0

    # Health decays if hunger or happiness critical, or if sick
    if (
        pet.hunger <= CRITICAL_THRESHOLD
        or pet.happiness <= CRITICAL_THRESHOLD
        or pet.is_sick
    ):
        health_delta = -BASE_HEALTH_DECAY
        if pet.is_sick:
            health_delta -= SICK_HEALTH_DECAY

    return hunger_delta, happiness_delta, health_delta


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that handles Decimal by converting to int/float."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            if obj == int(obj):
                return int(obj)
            return float(obj)
        return super().default(obj)
