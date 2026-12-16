import pytest

from deskpilot import keys


def test_simple_names():
    assert keys.parse_combo("Return") == [keys.VK_RETURN]
    assert keys.parse_combo("enter") == [keys.VK_RETURN]
    assert keys.parse_combo("Escape") == [keys.VK_ESCAPE]
    assert keys.parse_combo("F5") == [0x74]
    assert keys.parse_combo("Page_Down") == [0x22]


def test_combos_keep_press_order():
    assert keys.parse_combo("ctrl+s") == [keys.VK_CONTROL, ord("S")]
    assert keys.parse_combo("ctrl+shift+Escape") == [keys.VK_CONTROL, keys.VK_SHIFT, keys.VK_ESCAPE]
    assert keys.parse_combo("alt+Tab") == [keys.VK_MENU, keys.VK_TAB]
    assert keys.parse_combo("super") == [keys.VK_LWIN]
    assert keys.parse_combo("win+d") == [keys.VK_LWIN, ord("D")]


def test_letters_in_combos_are_case_insensitive():
    assert keys.parse_combo("ctrl+S") == keys.parse_combo("ctrl+s")


def test_plus_key():
    assert keys.parse_combo("ctrl++")[0] == keys.VK_CONTROL
    assert len(keys.parse_combo("ctrl++")) >= 2


def test_unknown_key_raises():
    with pytest.raises(KeyError):
        keys.parse_combo("ctrl+nosuchkey")
    with pytest.raises(KeyError):
        keys.parse_combo("")


def test_modifiers_only_for_clicks():
    assert keys.parse_modifiers("shift") == [keys.VK_SHIFT]
    assert keys.parse_modifiers("ctrl+shift") == [keys.VK_CONTROL, keys.VK_SHIFT]
    assert keys.parse_modifiers(None) == []
    with pytest.raises(KeyError):
        keys.parse_modifiers("ctrl+a")
