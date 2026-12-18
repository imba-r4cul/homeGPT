"""Validate the generated MIT App Inventor archive against the Python API."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from build_homegpt_app import build_project
import mobile_server
import racul


class ProjectTests(unittest.TestCase):
    def test_app_contract(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        archive = Path(folder.name) / "fixture.aia"
        host, key = "127.0.0.1", "test"
        build_project(archive, host, key)
        with ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            props = dict(line.split("=", 1) for line in
                         z.read("youngandroidproject/project.properties").decode().splitlines())
            self.assertEqual(props["name"], "HomeGPTAlerts")
            path = "src/" + props["main"].replace(".", "/")
            screen = json.loads(z.read(path+".scm").decode().splitlines()[2])["Properties"]
            root = ET.fromstring(z.read(path+".bky"))
        for e in root.iter():
            e.tag = e.tag.split("}")[-1]
        components = {}

        def collect(node):
            self.assertNotIn(node["$Name"], components)
            components[node["$Name"]] = node["$Type"]
            for child in node.get("$Components", []):
                collect(child)

        collect(screen)
        ids = [b.get("id") for b in root.iter("block")]
        self.assertEqual(len(ids), len(set(ids)))
        for mutation in root.iter("mutation"):
            if "instance_name" in mutation.attrib:
                self.assertEqual(components[mutation.get("instance_name")], mutation.get("component_type"))
        events = {(b.find("mutation").get("instance_name"), b.find("mutation").get("event_name")): b
                  for b in root.findall("block[@type='component_event']")}
        sent = []
        client = mobile_server.create_app(key, racul.phone_status, sent.extend).test_client()
        headers = {"X-HomeGPT-Key": key}
        connect = events["ConnectButton", "Click"]
        self.assertIn("X-HomeGPT-Key", list(connect.itertext()))
        self.assertFalse(set(components.values()) & {"TextBox", "PasswordTextBox", "TinyDB"})
        self.assertIn(f"http://{host}:5000", list(connect.itertext()))
        self.assertIn(key, list(connect.itertext()))
        for name, kind in components.items():
            if kind != "Button" or name == "ConnectButton":
                continue
            event = events[name, "Click"]
            self.assertIsNotNone(event.find(".//mutation[@method_name='PostText']"))
            route, = [f.text for f in event.iter("field") if (f.text or "").startswith("/")]
            sent.clear()
            self.assertEqual(client.post(route, headers=headers).status_code, 200)
            target = name.removesuffix("On").removesuffix("Off").upper()
            state = "ON" if name.endswith("On") else "OFF"
            expected = ["ALL_OFF", "FAN_OFF"] if target == "EVERYTHING" else [
                ("ALL" if target == "LIGHTS" else target) + "_" + state]
            self.assertEqual(sent, expected)
        self.assertEqual(sum(k == "Button" for k in components.values()), 14)
        response = client.get("/status", headers=headers)
        self.assertEqual(response.status_code, 200)
        for event in [connect, events["Refresh", "Timer"]]:
            self.assertIn("/status", list(event.itertext()))
            self.assertIsNotNone(event.find(".//mutation[@method_name='Get']"))
        keys = {v.find(".//field").text for v in events["Api", "GotText"].findall(".//value[@name='KEY']")}
        self.assertEqual(keys, set(response.json) | {"message"})
        self.assertEqual(components["KitchenAlerts"], "Notifier")
        self.assertIsNotNone(events["Api", "GotText"].find(".//mutation[@method_name='ShowAlert']"))
        self.assertIn("?since=", list(events["Refresh", "Timer"].itertext()))

    def test_local_phrases(self):
        commands = racul.parse_commands(Path(racul.__file__).with_name("local_commands.json").read_bytes())
        self.assertEqual(commands["what's your name"], commands["what is your name"])
        self.assertEqual(commands["give me a room update"], ("CLIMATE", None))

    def test_host_override(self):
        with patch.dict("os.environ", HOMEGPT_HOST="127.0.0.1"):
            self.assertEqual(mobile_server.lan_address(), "127.0.0.1")
