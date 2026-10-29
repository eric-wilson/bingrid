"""Can preset library (data) tests: order, well-formedness, custom-can note."""
import pytest

from bingrid.cans import PRESETS, CanPreset, preset_names, type_help

EXPECTED_ORDER = [
    "soda", "soda_slim", "soup_small", "soup_reg", "chunky", "tall",
]


def test_presets_have_all_names_in_order_with_soda_first():
    assert list(PRESETS) == EXPECTED_ORDER
    assert preset_names() == tuple(EXPECTED_ORDER)
    assert preset_names()[0] == "soda"


def test_every_entry_is_well_formed():
    for name, preset in PRESETS.items():
        assert preset.name == name
        assert preset.diameter > 0
        assert preset.length > 0


def test_can_preset_rejects_non_positive_dimensions():
    with pytest.raises(ValueError):
        CanPreset("bad", 0.0, 100.0)
    with pytest.raises(ValueError):
        CanPreset("bad", -1.0, 100.0)
    with pytest.raises(ValueError):
        CanPreset("bad", 66.0, 0.0)
    with pytest.raises(ValueError):
        CanPreset("bad", 66.0, -5.0)


def test_type_help_lists_every_type_and_custom_note():
    text = type_help()
    for name in EXPECTED_ORDER:
        assert name in text
    assert "--can-dia" in text
    assert "--can-length" in text


def test_preset_names_does_not_contain_custom():
    assert "custom" not in preset_names()
