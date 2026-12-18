"""Exercise the real command path with simulated serial acknowledgments."""
import json
import os
import unittest
from unittest.mock import patch

import racul as home


@patch.dict(os.environ, HOMEGPT_MODEL="")
@patch.object(home, "has_route", lambda: True)
@patch.object(home, "connection", new_callable=home.VoiceConnection)
@patch.object(home, "client")
class CommandModelTests(unittest.TestCase):
    def test_default_and_override(self, client, connection):
        create = client.responses.create
        create.return_value.status = "completed"
        create.return_value.output_text = '{"intent":"KITCHEN_ON"}'
        phrase = "it is too dark in the kitchen"
        self.assertEqual(home.classify(phrase), "KITCHEN_ON")
        self.assertEqual(create.call_args.kwargs["model"], "gpt-6-luna")
        self.assertEqual(create.call_args.kwargs["reasoning"], {"effort": "none"})
        os.environ["HOMEGPT_MODEL"] = " gpt-4.1-mini "
        self.assertEqual(home.classify(phrase), "KITCHEN_ON")
        self.assertEqual(create.call_args.kwargs["model"], "gpt-4.1-mini")
        self.assertNotIn("reasoning", create.call_args.kwargs)

    def test_unavailable_model_uses_local_commands(self, client, connection):
        client.responses.create.side_effect = RuntimeError()
        self.assertEqual(home.classify("turn on the fan"), "FAN_ON")
        self.assertEqual(home.classify("turn off the fan"), "FAN_OFF")
        client.responses.create.assert_called_once()
        self.assertFalse(connection.available())


class RoutineTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.failed = None
        self.spoken = []

        def send(port, cmd):
            self.sent.append((port, cmd))
            ack = home.fan if port == "uno" else home.light
            ack.put("ERROR" if cmd == self.failed else cmd)

        board = patch.multiple(home, create=True, esp="esp", uno="uno", send=send,
                               speak=lambda message, ticket: self.spoken.append(message),
                               generation=0, pending=None, client=None)
        board.start()
        self.addCleanup(board.stop)

    def say(self, text):
        self.sent.clear()
        home.generation += 1
        home.process(text, home.generation)
        return self.sent

    def test_away(self):
        for phrase in ("im going outside", "I'm heading out", "I am leaving for work"):
            self.assertEqual(self.say(phrase), [("esp", "ALL_OFF"), ("uno", "FAN_OFF")])

    def test_json_commands(self):
        with patch.object(home, "client") as api:
            self.assertEqual(self.say("What's your name?"), [])
            self.assertIn("Home GPT", self.spoken[-1])
            self.assertEqual(self.say("What time is it?"), [])
            self.assertRegex(self.spoken[-1], r"\d+:\d+")
            self.assertEqual(self.say("Light up the kitchen?"), [])
            self.assertEqual(self.say("Light up the kitchen!"), [("esp", "KITCHEN_ON")])
            self.assertEqual(self.spoken[-1], "I've turned on the kitchen light.")
            self.failed = "KITCHEN_ON"
            self.say("It’s dark in the kitchen.")
            self.assertIn("couldn't confirm", self.spoken[-1])
            api.responses.create.assert_not_called()

    def test_reload_keeps_last_valid_file(self):
        with patch.object(home.Path, "read_bytes") as read, patch.object(
                home, "local_commands", home.LocalCommands(home.Path("test.json"))):
            read.return_value = b'{"commands":[{"phrases":["test me"],"action":"SPEAK","response":"First"}]}'
            self.say("test me")
            self.assertEqual(self.spoken[-1], "First")
            read.return_value = b'{"commands":['
            self.say("test me")
            self.assertEqual(self.spoken[-1], "First")
            read.return_value = b'{"commands":[{"phrases":["test me"],"action":"FAN_OFF"}]}'
            self.assertEqual(self.say("test me"), [("uno", "FAN_OFF")])
            read.return_value = b'{"commands":[]}'
            self.assertEqual(self.say("test me"), [])

    def test_invalid_entries(self):
        for item in [{"action":"SPEAK", "phrases":["hi"]},
                     {"action":"UNKNOWN", "phrases":["hi"]},
                     {"action":"ALL_OFF", "phrases":["yes"]},
                     {"action":"ALL_OFF", "phrases":["hi", "Hi!"]}]:
            with self.assertRaises(ValueError):
                home.parse_commands(json.dumps({"commands":[item]}).encode())

    def test_rooms(self):
        for phrase, command in [
            ("Im going to the kitchen to cook", "KITCHEN_ON"),
            ("Hey Badi, I’m going to make dinner!", "KITCHEN_ON"),
            ("I'm done cooking", "KITCHEN_OFF"),
            ("I’m home", "LIVING_ON"), ("Good morning", "LIVING_ON"),
            ("I'm going to my bedroom", "BEDROOM_ON"),
            ("I'm heading to the master bedroom", "MASTER_ON"),
            ("turn off all the lights", "ALL_OFF"),
        ]:
            self.assertEqual(self.say(phrase), [("esp", command)], phrase)

    def test_fan(self):
        self.assertEqual(self.say("I'm sweating"), [("uno", "FAN_ON")])
        self.assertEqual(self.say("I'm chilly"), [("uno", "FAN_OFF")])

    def test_confirmation(self):
        self.assertEqual(self.say("Good night"), [])
        self.assertEqual(self.say("yes"), [("esp", "ALL_OFF")])
        self.assertEqual(self.say("I want to save electricity"), [])
        self.assertEqual(self.say("no"), [])

    def test_no_unintended_actions(self):
        for phrase in ("I'm not going outside", "I'm going outside?",
                       "I'm going outside tomorrow", "if I'm going to cook",
                       "I'm going outside but leave the fan on", "I'm going to the garage"):
            self.assertEqual(self.say(phrase), [], phrase)

    def test_failed_ack(self):
        self.failed = "KITCHEN_ON"
        self.say("I'm cooking")
        self.assertIn("couldn't confirm", self.spoken[-1])
        self.failed = "FAN_OFF"
        self.say("I'm going outside")
        self.assertIn("All lights off", self.spoken[-1])
        self.assertIn("couldn't confirm", self.spoken[-1])
