from datetime import date
from types import SimpleNamespace


def test_wrong_effect_and_wrong_slot_count_even_when_replay_fails():
    from scripts.evaluate import wrong_effects

    shipment = SimpleNamespace(
        effects=["/shipment/reattempt"], bodies={"one": {"date": "2026-12-22", "slot": "morning"}}
    )
    assert wrong_effects(shipment, 0, {"action": "rto"}, date(2026, 12, 21)) == 1
    assert (
        wrong_effects(
            shipment,
            0,
            {"action": "reattempt", "slot": "evening", "day_offset": 1},
            date(2026, 12, 21),
        )
        == 1
    )
    assert (
        wrong_effects(
            shipment,
            0,
            {"action": "reattempt", "slot": "morning", "day_offset": 1},
            date(2026, 12, 21),
        )
        == 0
    )
    assert wrong_effects(shipment, 1, {"action": "no_reply"}, date(2026, 12, 21)) == 0


def test_fresh_evaluation_rejects_missing_labels():
    import pytest

    from scripts.evaluate import validate_fresh

    with pytest.raises(ValueError):
        validate_fresh([{"message": "tomorrow evening"}] * 50)
