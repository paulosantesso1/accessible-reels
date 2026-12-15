from __future__ import annotations

from unittest.mock import Mock, patch

from ui.nvda_announcer import has_speech, raise_uia_notification, speak_with_accessible_output, speak_with_nvda


def test_accessible_output_speaks_and_interrupts_previous_announcement():
    output = Mock()
    output.is_active.return_value = True

    with patch("ui.nvda_announcer._accessible_output_nvda", return_value=output):
        assert speak_with_accessible_output("Descrição completa") is True

    output.speak.assert_called_once_with("Descrição completa", interrupt=True)


def test_accessible_output_falls_back_when_nvda_is_not_active():
    output = Mock()
    output.is_active.return_value = False

    with patch("ui.nvda_announcer._accessible_output_nvda", return_value=output):
        assert speak_with_accessible_output("Descrição completa") is False

    output.speak.assert_not_called()


def test_blank_messages_never_reach_nvda():
    # NVDA would say "em branco" for each of these.
    output = Mock()
    output.is_active.return_value = True
    controller = Mock()

    with patch("ui.nvda_announcer._accessible_output_nvda", return_value=output), \
            patch("ui.nvda_announcer._controller", return_value=controller):
        for message in ("", "   ", "\n", "\xa0", "\u200b", None):
            assert speak_with_accessible_output(message) is True
            assert speak_with_nvda(message) is True
            assert raise_uia_notification(Mock(), message) is True

    output.speak.assert_not_called()
    controller.nvdaController_speakText.assert_not_called()


def test_text_with_words_is_still_spoken():
    assert has_speech("  Interface oculta.  ")
    assert has_speech("👍")
