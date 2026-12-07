"""User-interface languages (English / Traditional Chinese)."""
import re

import pytest

from app import i18n


@pytest.fixture(autouse=True)
def english_afterwards():
    yield
    i18n.set_language("en", save=False)


def test_round_trip_static_texts():
    for text in ("Open STEP / IGES…", "Fit  (F)", "FILE ▾", "Selection:", "Hover the model to query thickness"):
        i18n.set_language("zh_TW", save=False)
        zh = i18n.tr_any(text)
        assert re.search(r"[一-鿿]", zh), text
        assert i18n.tr_any(zh) == zh  # idempotent
        i18n.set_language("en", save=False)
        assert i18n.tr_any(zh) == text


def test_templates_and_messages():
    i18n.set_language("zh_TW", save=False)
    assert i18n.tr("Saved {path}", path="a.npz") == "已儲存 a.npz"
    assert i18n.tr_message("Solid.1: Sphere: bisection 3") == "Solid.1: 內切球：二分法 3"
    assert i18n.tr_message("Reading part.stp") == "讀取 part.stp"
    i18n.set_language("en", save=False)
    assert i18n.tr_message("內切球：二分法 3") == "Sphere: bisection 3"


def test_dfm_band_names():
    i18n.set_language("en", save=False)
    assert i18n.tr("嚴重過薄") == "Very thin"
    i18n.set_language("zh_TW", save=False)
    assert i18n.tr("嚴重過薄") == "嚴重過薄"


def test_translations_keep_template_fields():
    for key, zh in i18n.ZH.items():
        assert set(re.findall(r"\{(\w+)\}", key)) == set(re.findall(r"\{(\w+)\}", zh)), key


def test_unknown_language_falls_back_to_english():
    i18n.set_language("xx", save=False)
    assert i18n.language() == "en"
