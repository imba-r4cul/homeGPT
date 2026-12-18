"""Exercise API-first routing without a network, a microphone or serial devices."""
import os
import unittest
from unittest.mock import Mock, patch

import racul as home


class VoiceConnectionTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.speech = self.api.audio.transcriptions.create
        self.speech.return_value.text = "Turn on the kitchen light."
        self.ai = self.api.responses.create
        self.ai.return_value.status = "completed"
        self.ai.return_value.output_text = '{"intent":"KITCHEN_ON"}'
        self.vosk = Mock()
        self.vosk.return_value.FinalResult.return_value = '{"text":"turn on the fan"}'
        self.link = home.VoiceConnection()
        self.execute = Mock(return_value="Done")
        for p in (patch.multiple(home, client=self.api, connection=self.link, pending=None,
                                 execute=self.execute, speak=Mock(), speech_model="gpt-transcribe"),
                  patch.object(home, "has_route", return_value=True),
                  patch.dict(os.environ, HOMEGPT_MODEL="")):
            p.start()
            self.addCleanup(p.stop)

    def run_voice(self, quick="turn on the fan"):
        text, online = home.transcribe(b"\x01\x00"*1600, None, self.vosk, quick)
        home.process(text, home.generation, allow_api=online)
        return self.execute.call_args.args[0]

    def test_online_ignores_fast_guess(self):
        self.assertEqual(self.run_voice(), "KITCHEN_ON")
        self.speech.assert_called_once()
        self.ai.assert_called_once()
        self.assertEqual(self.ai.call_args.kwargs["model"], "gpt-6-luna")
        self.assertEqual(self.ai.call_args.kwargs["input"], "turn on the kitchen light")
        self.vosk.assert_not_called()

    @patch.object(home, "reachable", side_effect=[False, True])
    @patch.object(home.time, "monotonic")
    def test_disconnected_then_recovered(self, clock, probe):
        clock.return_value = 10
        self.link.check("https://example.invalid/")
        self.assertEqual(self.run_voice(), "FAN_ON")
        self.assertEqual(self.run_voice(""), "FAN_ON")
        self.vosk.assert_called_once()
        self.ai.assert_not_called()
        self.speech.assert_not_called()
        clock.return_value = 13
        self.link.check("https://example.invalid/")
        self.assertEqual(self.run_voice(), "KITCHEN_ON")
        self.assertEqual(self.execute.call_count, 3)
        self.ai.assert_called_once()
        self.speech.assert_called_once()

    def test_failed_speech_stays_local_even_if_reconnected(self):
        self.speech.side_effect = ConnectionError()
        text, online = home.transcribe(b"\x01\x00"*1600, None, self.vosk)
        self.assertFalse(self.link.available())
        with patch.object(home, "reachable", return_value=True), patch.object(
                home.time, "monotonic", return_value=self.link.next_check):
            self.link.check("https://example.invalid/")
        self.assertTrue(self.link.available())
        home.process(text, home.generation, allow_api=online)
        self.ai.assert_not_called()
        self.execute.assert_called_once_with("FAN_ON", home.generation, None)

    def test_model_failure_also_pauses_cloud_speech(self):
        self.ai.side_effect = TimeoutError()
        self.assertEqual(self.run_voice(), "KITCHEN_ON")
        self.assertEqual(self.run_voice(), "FAN_ON")
        self.speech.assert_called_once()
        self.ai.assert_called_once()

    def test_ambiguous_response_does_not_use_fast_guess(self):
        self.ai.return_value.output_text = '{"intent":"ASK"}'
        self.assertEqual(self.run_voice(), "ASK")

    def test_forced_offline(self):
        with patch.object(home, "client", None):
            self.assertEqual(self.run_voice(), "FAN_ON")
        self.speech.assert_not_called()
        self.ai.assert_not_called()

    def test_wifi_lost_before_next_background_check(self):
        with patch.object(home, "has_route", return_value=False):
            self.assertEqual(self.run_voice(), "FAN_ON")
        self.speech.assert_not_called()
        self.ai.assert_not_called()

    def test_old_probe_does_not_override_new_failure(self):
        def in_flight(url):
            self.link.failed("Speech", TimeoutError())
            return True
        with patch.object(home, "reachable", side_effect=in_flight):
            self.link.check("https://example.invalid/")
        self.assertFalse(self.link.available())
