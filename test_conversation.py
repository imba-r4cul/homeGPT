import json
import threading
import queue
import unittest
from unittest.mock import Mock, patch

import racul as h
import badi_google as google
from badi_chat import Conversation


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.create = self.api.responses.create
        self.create.return_value.status = "completed"
        self.create.return_value.output_text = json.dumps(dict(mode="answer", answer="Plants use sunlight."))
        self.voice = Mock()
        self.board = Mock(return_value="Done.")
        p = patch.multiple(h, client=self.api, chat=Conversation(), generation=1, pending=None,
                           follow_ticket=None, speak=self.voice, execute=self.board, wake_enabled=True,
                           connection=Mock(available=lambda:True))
        p.start()
        self.addCleanup(p.stop)

    def say(self, text):
        h.generation += 1
        h.process(text, h.generation)

    def test_memory_and_expiry(self):
        with patch("badi_chat.time.monotonic") as clock:
            clock.return_value = 100
            self.say("What is photosynthesis?")
            self.assertEqual(h.chat.follow[0], h.generation)
            clock.return_value = 159
            self.say("Why do plants need it?")
            history = self.create.call_args.kwargs["input"]
            self.assertEqual(history[1]["content"], "Plants use sunlight.")
            clock.return_value = 160
            h.chat.expire()
            self.assertEqual(len(h.chat.turns), 1)
            clock.return_value = 219
            self.say("What is a tree?")
            self.assertEqual(len(self.create.call_args.kwargs["input"]), 1)
            self.say("Stop listening")
            self.assertFalse(h.chat.turns)
            self.assertIsNone(h.chat.follow)
        self.board.assert_not_called()

    def test_no_execution_from_conversation(self):
        self.create.return_value.output_text = '{"mode":"answer","answer":"FAN_ON"}'
        self.say("What does turn on the fan mean?")
        self.board.assert_not_called()
        self.voice.assert_called_once_with("FAN_ON", h.generation)

    def test_followup_confirmation(self):
        h.follow_ticket = 2
        self.say("I'm sweating")
        self.board.assert_not_called()
        self.assertEqual(h.pending[0], "FAN_ON")
        self.say("No")
        self.board.assert_not_called()
        h.follow_ticket = 4
        self.say("I'm sweating")
        self.say("Yes")
        self.board.assert_called_once_with("FAN_ON", h.generation, None)

    def test_offline_and_opt_out(self):
        h.process("Where is London?", 1, allow_api=False)
        self.create.assert_not_called()
        self.assertIsNone(h.chat.follow)
        with patch.object(h.sys, "argv", ["racul.py", "--no-follow-up"]):
            self.say("What is London?")
            self.assertIsNone(h.chat.follow)

    def test_automatic_listen_with_simulated_microphone(self):
        idle, play, stop = queue.Queue(), queue.Queue(), threading.Event()
        esp, uno, detector = Mock(), Mock(), Mock()
        for _ in range(10):
            idle.put(bytes(320))
        esp.write.side_effect = lambda data: play.put("PLAY_OK")
        def send(port, action):
            if action == "LISTEN_ON":
                for frame in [b"\x00\x10"*160]*20 + [bytes(320)]*48:
                    idle.put(frame)
        def finish(ticket, audio):
            stop.set()
            self.assertEqual(ticket, h.follow_ticket)
            self.assertTrue(audio)
        with patch.multiple(h, create=True, idle=idle, play=play, stop=stop, esp=esp, uno=uno,
                            send=send, finish=finish, stream=queue.Queue(), last_end=(0, 0)):
            h.offer_follow_up(1)
            timeout = threading.Timer(2, stop.set)
            timeout.start()
            try:
                h.wake_loop(None, detector)
            finally:
                timeout.cancel()
            self.assertEqual(h.follow_ticket, 2)
            self.assertEqual(esp.write.call_count, 8)
            detector.return_value.AcceptWaveform.assert_not_called()

    @patch.object(google, "lookup", return_value="Google result")
    def test_lookup_has_no_board_access(self, lookup):
        self.create.return_value.output_text = json.dumps(dict(mode="nearby", query="pharmacy", area=""))
        self.say("Where is the nearest pharmacy?")
        lookup.assert_called_once_with("nearby", "pharmacy", "")
        self.assertNotIn("Google result", h.chat.turns[0][2])
        self.board.assert_not_called()


@patch.object(google, "HOME", "London, UK")
@patch.object(google, "key", return_value="test-key")
@patch.object(google, "request")
class GoogleTests(unittest.TestCase):
    def test_missing_home_area(self, request, key):
        with patch.object(google, "HOME", ""):
            self.assertIn("HOMEGPT_LOCATION", google.lookup("weather", "", "here"))
            request.assert_not_called()

    place = {"places":[{"displayName":{"text":"London"}, "formattedAddress":"London, UK",
                         "location":{"latitude":51.5, "longitude":-0.1}}]}

    def test_weather(self, request, key):
        request.side_effect = [self.place, {"weatherCondition":{"description":{"text":"Partly Cloudy"}},
                                             "temperature":{"degrees":28}}]
        self.assertEqual(google.lookup("weather", "", "here"),
                         "According to Google Maps, it's currently 28 degrees and partly cloudy in London.")
        self.assertEqual(request.call_args_list[0].args[2]["textQuery"], google.HOME)
        self.assertIn("currentConditions:lookup", request.call_args.args[0])

    def test_forecast(self, request, key):
        for mode, low, high, chance, ending in [
            ("today", 27, 31, 20, ", with a 20 percent chance of rain."),
            ("tomorrow", 26, 30, 40, ", with a 40 percent chance of rain."),
            ("today", 25, 29, 80, ", with an 80 percent chance of rain. You might want to bring an umbrella."),
            ("today", 26, 30, None, "."),
        ]:
            day = {"minTemperature":{"degrees":low}, "maxTemperature":{"degrees":high}}
            if chance is not None:
                day["daytimeForecast"] = {"precipitation":{"probability":{"percent":10}}}
                day["nighttimeForecast"] = {"precipitation":{"probability":{"percent":chance}}}
            days = [day, {}] if mode == "today" else [{}, day]
            request.side_effect = [self.place, {"forecastDays":days}]
            self.assertEqual(google.lookup(mode, "", ""),
                             f"According to Google Maps, {mode} in London, it'll be around "
                             f"{low} to {high} degrees{ending}")
        self.assertIn("forecast/days:lookup", request.call_args.args[0])

    def test_route(self, request, key):
        request.side_effect = [self.place, self.place, {"routes":[{"distanceMeters":8100,"duration":"720s"}]}]
        self.assertIn("12 minutes", google.lookup("route", "Airport", "home"))
        self.assertIn("computeRoutes", request.call_args.args[0])

    def test_nearby(self, request, key):
        request.side_effect = [self.place, self.place]
        self.assertIn("London, UK", google.lookup("nearby", "pharmacy", ""))
        self.assertIn("locationBias", request.call_args.args[2])

    def test_no_key(self, request, key):
        key.return_value = ""
        self.assertIn("API key", google.lookup("weather", "", ""))
        request.assert_not_called()
