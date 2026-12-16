import json

from deskpilot.config import MODES, Settings


def test_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings(mode="thorough", turbo=True, max_steps=42, screenshot_long_edge=1600)
    s.save(path)
    loaded = Settings.load(path)
    assert (loaded.mode, loaded.turbo, loaded.max_steps, loaded.screenshot_long_edge) == ("thorough", True, 42, 1600)


def test_bad_values_are_normalized(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "nope", "max_steps": 99999, "screenshot_long_edge": 777, "unknown": 1}))
    s = Settings.load(path)
    assert s.mode == "balanced" and s.max_steps == 300 and s.screenshot_long_edge == 1280


def test_unreadable_file_gives_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    assert Settings.load(path) == Settings()


def test_modes_use_current_models():
    assert MODES["balanced"].model == "claude-opus-5-5"
    assert MODES["fast"].model == "claude-haiku-5-5"
    assert not MODES["fast"].fallbacks  # Haiku 5.5 has no server-side fallback


def test_provider_defaults_and_validation(tmp_path):
    path = tmp_path / "settings.json"
    assert Settings().provider == "local"  # free by default
    path.write_text(json.dumps({"provider": "openai", "openai_model": "  "}))
    s = Settings.load(path)
    assert s.provider == "openai" and s.openai_model == "gpt-6.2-sol"
    path.write_text(json.dumps({"provider": "gemini"}))
    assert Settings.load(path).provider == "local"


def test_chatgpt_host_id_is_created_once_and_kept(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"provider": "openai"}))
    first = Settings.load(path).chatgpt_host_id
    assert first.startswith("urn:uuid:")
    assert Settings.load(path).chatgpt_host_id == first
