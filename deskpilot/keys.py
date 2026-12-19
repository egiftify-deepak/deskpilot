"""Key names in Claude's key/hold_key actions (xdotool style) mapped to Windows virtual keys.

Windows virtual-key codes are DeskPilot's key codes on every platform (see platforms/base.py).
"""

from __future__ import annotations

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RETURN = 0x0D
VK_TAB = 0x09
VK_ESCAPE = 0x1B

_NAMES: dict[str, int] = {
    "return": VK_RETURN, "enter": VK_RETURN, "kp_enter": VK_RETURN,
    "tab": VK_TAB, "iso_left_tab": VK_TAB,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E, "del": 0x2E, "kp_delete": 0x2E,
    "escape": VK_ESCAPE, "esc": VK_ESCAPE,
    "home": 0x24, "end": 0x23,
    "page_up": 0x21, "pageup": 0x21, "prior": 0x21,
    "page_down": 0x22, "pagedown": 0x22, "next": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "arrowup": 0x26, "arrowdown": 0x28, "arrowleft": 0x25, "arrowright": 0x27,  # OpenAI key names
    "pgup": 0x21, "pgdn": 0x22, "spacebar": 0x20,
    "insert": 0x2D,
    "ctrl": VK_CONTROL, "control": VK_CONTROL, "control_l": 0xA2, "control_r": 0xA3,
    "alt": VK_MENU, "alt_l": 0xA4, "alt_r": 0xA5, "option": VK_MENU,
    "shift": VK_SHIFT, "shift_l": 0xA0, "shift_r": 0xA1,
    "super": VK_LWIN, "super_l": VK_LWIN, "super_r": 0x5C, "win": VK_LWIN, "windows": VK_LWIN,
    "meta": VK_LWIN, "cmd": VK_LWIN, "command": VK_LWIN,
    "caps_lock": 0x14, "capslock": 0x14,
    "print": 0x2C, "printscreen": 0x2C,
    "menu": 0x5D, "apps": 0x5D,
    "pause": 0x13, "num_lock": 0x90, "scroll_lock": 0x91,
    "minus": 0xBD, "equal": 0xBB, "plus": 0xBB, "comma": 0xBC, "period": 0xBE,
    "slash": 0xBF, "backslash": 0xDC, "semicolon": 0xBA, "apostrophe": 0xDE,
    "grave": 0xC0, "bracketleft": 0xDB, "bracketright": 0xDD,
    "kp_add": 0x6B, "kp_subtract": 0x6D, "kp_multiply": 0x6A, "kp_divide": 0x6F, "kp_decimal": 0x6E,
    "xf86audioraisevolume": 0xAF, "volumeup": 0xAF,
    "xf86audiolowervolume": 0xAE, "volumedown": 0xAE,
    "xf86audiomute": 0xAD, "volumemute": 0xAD,
    "xf86audioplay": 0xB3, "mediaplaypause": 0xB3,
    "xf86audionext": 0xB0, "xf86audioprev": 0xB1,
    "browser_back": 0xA6, "browser_forward": 0xA7,
}
_NAMES.update({f"f{i}": 0x6F + i for i in range(1, 25)})
_NAMES.update({f"kp_{i}": 0x60 + i for i in range(10)})

# US-layout fallback for punctuation the platform can't map (tests, other layouts).
_US_PUNCT: dict[str, tuple[int, bool]] = {
    "-": (0xBD, False), "_": (0xBD, True), "=": (0xBB, False), "+": (0xBB, True),
    "[": (0xDB, False), "{": (0xDB, True), "]": (0xDD, False), "}": (0xDD, True),
    "\\": (0xDC, False), "|": (0xDC, True), ";": (0xBA, False), ":": (0xBA, True),
    "'": (0xDE, False), '"': (0xDE, True), ",": (0xBC, False), "<": (0xBC, True),
    ".": (0xBE, False), ">": (0xBE, True), "/": (0xBF, False), "?": (0xBF, True),
    "`": (0xC0, False), "~": (0xC0, True), " ": (0x20, False),
}

MODIFIERS = {VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}

# Keys that need KEYEVENTF_EXTENDEDKEY, or Windows sees the numpad variant.
EXTENDED = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,  # page up/down, end, home, arrows
    0x2D, 0x2E,  # insert, delete
    0x5B, 0x5C, 0x5D,  # windows keys, apps
    0x6F, 0x90,  # numpad divide, num lock
    0xA3, 0xA5,  # right ctrl, right alt
    0x2C,  # print screen
    0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3, 0xA6, 0xA7,  # media / browser keys
}


def _char_key(ch: str) -> list[int]:
    if ch.isalpha() and ch.isascii():
        # Letters in key combos are case-insensitive ("ctrl+S" is Ctrl+S, not Ctrl+Shift+S);
        # text is entered with the type action.
        return [ord(ch.upper())]
    if ch.isdigit() and ch.isascii():
        return [ord(ch)]
    native = _layout_key(ch)
    if native is not None:
        vk, shift = native
        return [VK_SHIFT, vk] if shift else [vk]
    if ch in _US_PUNCT:
        vk, shift = _US_PUNCT[ch]
        return [VK_SHIFT, vk] if shift else [vk]
    raise KeyError(f"Unknown key: {ch!r}")


def _layout_key(ch: str) -> tuple[int, bool] | None:
    from .platforms import UnsupportedPlatform, current

    try:
        return current().key_for_char(ch)
    except UnsupportedPlatform:
        return None


def parse_combo(text: str) -> list[int]:
    """'ctrl+shift+s' -> [VK_CONTROL, VK_SHIFT, ord('S')]. Order is press order."""
    if not text or not text.strip():
        raise KeyError("Empty key name")
    text = text.strip()
    tokens: list[str]
    if text == "+":
        tokens = ["+"]
    elif text.endswith("++"):
        tokens = [t for t in text[:-2].split("+") if t] + ["+"]
    else:
        tokens = [t.strip() for t in text.split("+") if t.strip()]
    vks: list[int] = []
    for token in tokens:
        name = token.lower().replace(" ", "_")
        if name in _NAMES:
            vk_list = [_NAMES[name]]
        elif len(token) == 1:
            vk_list = _char_key(token)
        else:
            raise KeyError(f"Unknown key: {token!r}")
        for vk in vk_list:
            if vk not in vks:
                vks.append(vk)
    return vks


def parse_modifiers(text: str | None) -> list[int]:
    """Modifier keys held during a click or scroll ('shift', 'ctrl+shift', ...)."""
    if not text:
        return []
    vks = parse_combo(text)
    bad = [vk for vk in vks if vk not in MODIFIERS]
    if bad:
        raise KeyError(f"Only shift, ctrl, alt and super can be held during a click, got {text!r}")
    return vks
