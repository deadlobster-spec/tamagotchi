"""
Unit tests for models.py
"""

import json
from datetime import datetime

from decimal import Decimal

from models import (
    ACHIEVEMENT_CATALOG,
    DEAD_DISPLAY,
    ILLNESS_CATALOG,
    SICK_DISPLAY,
    STAGE_DISPLAY,
    STAGE_THRESHOLDS,
    STAT_MAX,
    STAT_MIN,
    PetEvent,
    PetState,
    calculate_stat_decay,
    clamp_stat,
    create_default_pet,
    get_next_stage,
    should_evolve,
    _convert_decimal,
    DecimalEncoder,
)


class TestClampStat:
    """Tests for clamp_stat function."""

    def test_clamp_within_bounds(self):
        assert clamp_stat(50) == 50
        assert clamp_stat(0) == 0
        assert clamp_stat(100) == 100

    def test_clamp_below_min(self):
        assert clamp_stat(-10) == STAT_MIN
        assert clamp_stat(-100) == STAT_MIN

    def test_clamp_above_max(self):
        assert clamp_stat(110) == STAT_MAX
        assert clamp_stat(200) == STAT_MAX

    def test_custom_bounds(self):
        assert clamp_stat(50, 10, 90) == 50
        assert clamp_stat(5, 10, 90) == 10
        assert clamp_stat(95, 10, 90) == 90


class TestCreateDefaultPet:
    """Tests for create_default_pet function."""

    def test_creates_pet_with_defaults(self):
        pet = create_default_pet("test-1", "TestPet")

        assert pet.pet_id == "test-1"
        assert pet.name == "TestPet"
        assert pet.stage == "egg"
        assert pet.hunger == 100
        assert pet.happiness == 100
        assert pet.health == 100
        assert pet.age_ticks == 0
        assert pet.is_sick is False
        assert pet.illness_type is None
        assert pet.is_alive is True
        assert pet.feed_count == 0
        assert pet.play_count == 0
        assert pet.medicate_count == 0
        assert pet.revival_count == 0
        assert pet.perfect_care_ticks == 0
        assert pet.achievements == []
        assert pet.version == 1
        assert pet.created_at is not None
        assert pet.last_fed_at is None
        assert pet.last_tick_at is None
        assert len(pet.recent_events) == 1
        assert pet.recent_events[0]["type"] == "hatched"

    def test_created_at_is_iso_format(self):
        pet = create_default_pet("test-1", "TestPet")
        # Should be valid ISO format
        datetime.fromisoformat(pet.created_at.replace("Z", "+00:00"))


class TestGetNextStage:
    """Tests for get_next_stage function."""

    def test_egg_to_baby(self):
        assert get_next_stage("egg") == "baby"

    def test_baby_to_teen(self):
        assert get_next_stage("baby") == "teen"

    def test_teen_to_adult(self):
        assert get_next_stage("teen") == "adult"

    def test_adult_to_elder(self):
        assert get_next_stage("adult") == "elder"

    def test_elder_returns_none(self):
        assert get_next_stage("elder") is None

    def test_invalid_stage_returns_none(self):
        assert get_next_stage("invalid") is None


class TestShouldEvolve:
    """Tests for should_evolve function."""

    def test_egg_not_ready_at_tick_0(self):
        pet = create_default_pet("test", "Test")
        pet.age_ticks = 0
        pet.stage = "egg"
        assert should_evolve(pet) is False

    def test_egg_ready_at_tick_4(self):
        pet = create_default_pet("test", "Test")
        pet.age_ticks = 4
        pet.stage = "egg"
        assert should_evolve(pet) is True

    def test_baby_ready_at_tick_16(self):
        pet = create_default_pet("test", "Test")
        pet.age_ticks = 16
        pet.stage = "baby"
        assert should_evolve(pet) is True

    def test_baby_not_ready_at_tick_15(self):
        pet = create_default_pet("test", "Test")
        pet.age_ticks = 15
        pet.stage = "baby"
        assert should_evolve(pet) is False

    def test_dead_pet_never_evolves(self):
        pet = create_default_pet("test", "Test")
        pet.age_ticks = 100
        pet.stage = "adult"
        pet.is_alive = False
        assert should_evolve(pet) is False

    def test_elder_never_evolves(self):
        pet = create_default_pet("test", "Test")
        pet.age_ticks = 200
        pet.stage = "elder"
        assert should_evolve(pet) is False


class TestCalculateStatDecay:
    """Tests for calculate_stat_decay function."""

    def test_healthy_pet_no_health_decay(self):
        pet = create_default_pet("test", "Test")
        pet.hunger = 50
        pet.happiness = 50
        pet.health = 100
        pet.is_sick = False

        h_delta, hap_delta, hlth_delta = calculate_stat_decay(pet)

        assert h_delta == -3  # BASE_HUNGER_DECAY
        assert hap_delta == -2  # BASE_HAPPINESS_DECAY
        assert hlth_delta == 0  # No health decay when stats OK

    def test_critical_hunger_triggers_health_decay(self):
        pet = create_default_pet("test", "Test")
        pet.hunger = 20  # Below CRITICAL_THRESHOLD (25)
        pet.happiness = 50
        pet.health = 100
        pet.is_sick = False

        h_delta, hap_delta, hlth_delta = calculate_stat_decay(pet)

        assert hlth_delta == -1  # BASE_HEALTH_DECAY

    def test_critical_happiness_triggers_health_decay(self):
        pet = create_default_pet("test", "Test")
        pet.hunger = 50
        pet.happiness = 20  # Below CRITICAL_THRESHOLD
        pet.health = 100
        pet.is_sick = False

        h_delta, hap_delta, hlth_delta = calculate_stat_decay(pet)

        assert hlth_delta == -1

    def test_sick_triggers_extra_health_decay(self):
        pet = create_default_pet("test", "Test")
        pet.hunger = 50
        pet.happiness = 50
        pet.health = 100
        pet.is_sick = True

        h_delta, hap_delta, hlth_delta = calculate_stat_decay(pet)

        assert hlth_delta == -6  # BASE_HEALTH_DECAY (1) + SICK_HEALTH_DECAY (5)

    def test_both_critical_and_sick(self):
        pet = create_default_pet("test", "Test")
        pet.hunger = 20
        pet.happiness = 20
        pet.health = 100
        pet.is_sick = True

        h_delta, hap_delta, hlth_delta = calculate_stat_decay(pet)

        assert hlth_delta == -6  # Still just base + sick, not double


class TestPetState:
    """Tests for PetState dataclass."""

    def test_to_dynamodb_item(self):
        pet = create_default_pet("test-1", "TestPet")
        pet.achievements = ["first_meal", "hatched"]
        pet.illness_type = "syntax_flu"

        item = pet.to_dynamodb_item()

        assert item["pet_id"] == "test-1"
        assert isinstance(item["achievements"], list)
        assert "first_meal" in item["achievements"]
        assert item["illness_type"] == "syntax_flu"
        assert item["version"] == 1

    def test_to_dynamodb_item_empty_achievements(self):
        """Test that empty achievements list is stored as empty list (not empty set)."""
        pet = create_default_pet("test-1", "TestPet")
        pet.achievements = []
        pet.illness_type = None

        item = pet.to_dynamodb_item()

        assert item["pet_id"] == "test-1"
        assert isinstance(item["achievements"], list)
        assert item["achievements"] == []
        assert item["illness_type"] == ""

    def test_from_dynamodb_item(self):
        item = {
            "pet_id": "test-1",
            "name": "TestPet",
            "stage": "baby",
            "hunger": 80,
            "happiness": 70,
            "health": 90,
            "age_ticks": 10,
            "is_sick": False,
            "illness_type": "",
            "is_alive": True,
            "feed_count": 5,
            "play_count": 3,
            "medicate_count": 1,
            "revival_count": 0,
            "perfect_care_ticks": 2,
            "achievements": {"first_meal", "hatched"},
            "version": 5,
            "created_at": "2024-01-01T00:00:00Z",
            "last_fed_at": "2024-01-01T01:00:00Z",
            "last_tick_at": "2024-01-01T02:00:00Z",
            "recent_events": [],
        }

        pet = PetState.from_dynamodb_item(item)

        assert pet.pet_id == "test-1"
        assert pet.stage == "baby"
        assert pet.illness_type is None  # Empty string -> None
        assert set(pet.achievements) == {"first_meal", "hatched"}  # Set -> List (order not guaranteed)
        assert pet.version == 5

    def test_to_api_response(self):
        pet = create_default_pet("test-1", "TestPet")
        pet.stage = "teen"
        pet.hunger = 75
        pet.happiness = 80
        pet.health = 85
        pet.age_ticks = 20
        pet.achievements = ["first_meal"]

        response = pet.to_api_response()

        assert response["pet_id"] == "test-1"
        assert response["name"] == "TestPet"
        assert response["stage"] == "teen"
        assert response["stage_name"] == "Teen"
        assert response["hunger"] == 75
        assert response["happiness"] == 80
        assert response["health"] == 85
        assert response["age_ticks"] == 20
        assert response["age_hours"] == 5.0  # 20 * 0.25
        assert response["is_alive"] is True
        assert response["feed_count"] == 0
        assert len(response["achievements"]) == len(ACHIEVEMENT_CATALOG)
        assert response["achievements"][0]["unlocked"] is True  # first_meal
        assert "display" in response
        assert "status_summary" in response

    def test_get_display_healthy(self):
        pet = create_default_pet("test", "Test")
        pet.stage = "adult"
        pet.is_alive = True
        pet.is_sick = False

        display = pet.get_display()

        assert display == STAGE_DISPLAY["adult"]

    def test_get_display_sick(self):
        pet = create_default_pet("test", "Test")
        pet.stage = "teen"
        pet.is_alive = True
        pet.is_sick = True

        display = pet.get_display()

        assert display == SICK_DISPLAY["teen"]

    def test_get_display_dead(self):
        pet = create_default_pet("test", "Test")
        pet.is_alive = False

        display = pet.get_display()

        assert display == DEAD_DISPLAY

    def test_get_illness_name(self):
        pet = create_default_pet("test", "Test")
        pet.illness_type = "memory_leak_fever"

        name = pet.get_illness_name()

        assert name == "Memory Leak Fever"

    def test_get_illness_name_none(self):
        pet = create_default_pet("test", "Test")
        pet.illness_type = None

        name = pet.get_illness_name()

        assert name is None

    def test_get_status_summary_dead(self):
        pet = create_default_pet("test", "Test")
        pet.is_alive = False

        summary = pet.get_status_summary()

        assert "passed away" in summary
        assert "Revive" in summary

    def test_get_status_summary_sick(self):
        pet = create_default_pet("test", "Test")
        pet.is_alive = True
        pet.is_sick = True
        pet.illness_type = "syntax_flu"

        summary = pet.get_status_summary()

        assert "sick" in summary.lower()
        assert "Medicate" in summary

    def test_get_status_summary_critical(self):
        pet = create_default_pet("test", "Test")
        pet.is_alive = True
        pet.is_sick = False
        pet.hunger = 20

        summary = pet.get_status_summary()

        assert "critically low" in summary.lower()

    def test_get_status_summary_ok(self):
        pet = create_default_pet("test", "Test")
        pet.is_alive = True
        pet.is_sick = False
        pet.hunger = 80
        pet.happiness = 80

        summary = pet.get_status_summary()

        assert "happy and healthy" in summary.lower()


class TestPetEvent:
    """Tests for PetEvent dataclass."""

    def test_create_event(self):
        event = PetEvent.create("fed", "Fed pet 🍽️", {"amount": 25})

        assert event.type == "fed"
        assert event.message == "Fed pet 🍽️"
        assert event.details == {"amount": 25}
        assert event.timestamp is not None

    def test_to_dict(self):
        event = PetEvent.create("fed", "Fed pet", {"amount": 25})
        d = event.to_dict()

        assert d["type"] == "fed"
        assert d["message"] == "Fed pet"
        assert d["details"] == {"amount": 25}


class TestDecimalConversion:
    """Tests for Decimal conversion utilities."""

    def test_convert_decimal_int(self):
        """Test Decimal whole numbers convert to int."""
        assert _convert_decimal(Decimal("5")) == 5
        assert _convert_decimal(Decimal("100")) == 100
        assert isinstance(_convert_decimal(Decimal("5")), int)

    def test_convert_decimal_float(self):
        """Test Decimal with fractional part converts to float."""
        assert _convert_decimal(Decimal("5.5")) == 5.5
        assert _convert_decimal(Decimal("3.14159")) == 3.14159
        assert isinstance(_convert_decimal(Decimal("5.5")), float)

    def test_convert_decimal_nested_dict(self):
        """Test Decimal conversion in nested dict."""
        data = {"a": Decimal("1"), "b": {"c": Decimal("2.5")}}
        result = _convert_decimal(data)
        assert result["a"] == 1
        assert result["b"]["c"] == 2.5

    def test_convert_decimal_list(self):
        """Test Decimal conversion in list."""
        data = [Decimal("1"), Decimal("2.5"), 3]
        result = _convert_decimal(data)
        assert result == [1, 2.5, 3]

    def test_convert_decimal_set(self):
        """Test Decimal conversion in set."""
        data = {Decimal("1"), Decimal("2")}
        result = _convert_decimal(data)
        assert result == {1, 2}

    def test_decimal_encoder_json(self):
        """Test DecimalEncoder serializes Decimal to JSON."""
        data = {"value": Decimal("3.14"), "count": Decimal("42")}
        json_str = json.dumps(data, cls=DecimalEncoder)
        assert '"value": 3.14' in json_str
        assert '"count": 42' in json_str


class TestConstants:
    """Tests for constants."""

    def test_stage_thresholds_ordered(self):
        stages = ["egg", "baby", "teen", "adult", "elder"]
        for i in range(len(stages) - 1):
            assert STAGE_THRESHOLDS[stages[i]] < STAGE_THRESHOLDS[stages[i + 1]]

    def test_stage_display_has_all_stages(self):
        for stage in ["egg", "baby", "teen", "adult", "elder"]:
            assert stage in STAGE_DISPLAY
            assert "name" in STAGE_DISPLAY[stage]
            assert "emoji" in STAGE_DISPLAY[stage]
            assert "ascii" in STAGE_DISPLAY[stage]

    def test_sick_display_has_all_stages(self):
        for stage in ["egg", "baby", "teen", "adult", "elder"]:
            assert stage in SICK_DISPLAY

    def test_illness_catalog_not_empty(self):
        assert len(ILLNESS_CATALOG) > 0
        for illness in ILLNESS_CATALOG:
            assert "id" in illness
            assert "name" in illness
            assert "severity" in illness
            assert "health_penalty" in illness

    def test_achievement_catalog_not_empty(self):
        assert len(ACHIEVEMENT_CATALOG) > 0
        for ach in ACHIEVEMENT_CATALOG:
            assert "id" in ach
            assert "name" in ach
            assert "description" in ach
            assert "icon" in ach
            assert "condition" in ach
