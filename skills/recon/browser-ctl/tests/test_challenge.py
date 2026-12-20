# -*- coding: utf-8 -*-
"""challenge.py 的挑战分类单测。"""
import challenge
from challenge import classify


def _state(**overrides):
    base = {
        "title": "",
        "text": "",
        "text_len": 100,
        "hits": [],
        "visibility": "visible",
        "token": "",
    }
    base.update(overrides)
    return base


def test_slider_captcha_is_classified_for_human_handoff():
    result = classify(_state(hits=["#captcha-web-sdk-slider-move-btn"]))
    assert result["kind"] == "slider_captcha"
    assert result["detected"] is True
    assert result["token_present"] is False


def test_interactive_captcha_is_not_mistaken_for_a_normal_page():
    result = classify(_state(hits=["#captcha-overlay"]))
    assert result["kind"] == "interactive_captcha"
    assert result["detected"] is True


def test_turnstile_token_marks_the_widget_as_complete():
    result = classify(_state(hits=["div.cf-turnstile"], token="token-value"))
    assert result["kind"] == "turnstile_widget"
    assert result["token_present"] is True


def test_hidden_blank_requires_window_restore():
    result = classify(_state(hits=[], text_len=0, visibility="hidden"))
    assert result["kind"] == "hidden_blank"
    assert result["detected"] is True


def test_wait_clear_hands_slider_to_human(monkeypatch):
    monkeypatch.setattr(challenge, "detect", lambda tab: {
        "detected": True, "kind": "slider_captcha", "token_present": False,
    })
    result = challenge.wait_clear(None, timeout_s=5)
    assert result["cleared"] is False
    assert result["needs_human"] is True
    assert result["kind"] == "slider_captcha"


def test_wait_clear_accepts_turnstile_token(monkeypatch):
    monkeypatch.setattr(challenge, "detect", lambda tab: {
        "detected": True, "kind": "turnstile_widget", "token_present": True,
    })
    result = challenge.wait_clear(None, timeout_s=5)
    assert result["cleared"] is True
    assert result["kind"] == "turnstile_widget"
