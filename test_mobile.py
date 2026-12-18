import json
import threading
import time
import unittest
from unittest.mock import patch, Mock
from collections import deque
from queue import Queue
from urllib.request import Request, urlopen
from werkzeug.serving import make_server

import racul as home
from mobile_server import create_app, PhoneHandler


class PhoneTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.failed_command = None

        def send(port, command):
            self.sent.append(command)
            ack = home.light if port == "esp" else home.fan
            ack.put("ERROR" if self.failed_command == command else command)

        state = {key: "Unknown" for key in home.device_state}
        mock = patch.multiple(home, create=True, esp="esp", uno="uno", send=send,
                              device_state=state, alarm=threading.Event(),
                              sensors=(time.monotonic(), 25.2, 61))
        mock.start()
        self.addCleanup(mock.stop)
        self.app = create_app("test-key", home.phone_status, home.phone_control)
        self.client = self.app.test_client()
        self.headers = {"X-HomeGPT-Key": "test-key"}

    def test_kitchen_notifications(self):
        board = Mock()
        def feed(*values):
            home.stop.clear()
            def finish():
                home.stop.set()
                return b""
            lines = iter([f"ALERT:{value}\n".encode() for value in values])
            board.readline.side_effect = lambda: next(lines, None) or finish()
            home.monitor_uno()

        def poll(cursor=""):
            return self.client.get("/status?since="+cursor, headers=self.headers).json

        with patch.multiple(home, uno=board, stop=threading.Event(), generation=0, voice=Queue(),
                            ir_log=deque([("start", "", "")], maxlen=65)):
            first = poll()
            self.assertEqual(first["ir_notice"], "")
            feed("ON", "ON", "OFF", "OFF", "ON", "OFF")
            batch = poll(first["ir_cursor"])
            self.assertEqual(batch["ir_notice"].splitlines(), [home.IR_WARNING, home.IR_CLEAR]*2)
            self.assertEqual(len(batch["ir_history"].splitlines()), 4)
            self.assertEqual(poll(batch["ir_cursor"])["ir_notice"], "")
            self.assertEqual(poll()["ir_notice"], "")
            feed("ON")
            active = poll()
            self.assertEqual(active["ir_notice"], home.IR_WARNING)
            self.assertEqual(active["status"], "Kitchen alert")
            self.assertEqual(poll(active["ir_cursor"])["ir_notice"], "")
            feed("OFF")
            self.assertEqual(poll(active["ir_cursor"])["ir_notice"], home.IR_CLEAR)

    def test_access(self):
        self.assertEqual(self.client.get("/status").status_code, 401)
        self.assertEqual(self.client.post("/fan/on", headers={"X-HomeGPT-Key":"bad"}).status_code, 401)
        self.assertEqual(self.client.get("/fan/on", headers=self.headers).status_code, 405)
        self.assertEqual(self.client.post("/alert/off", headers=self.headers).status_code, 404)
        self.assertEqual(self.client.post("/fan/on", headers=self.headers,
                         environ_overrides={"REMOTE_ADDR":"8.8.8.8"}).status_code, 401)
        home.alarm.set()
        self.assertEqual(self.client.post("/fan/on", headers=self.headers).status_code, 409)
        self.assertFalse(self.sent)

    def test_sync(self):
        home.execute("LIVING_ON", home.generation)
        data = self.client.get("/status", headers=self.headers).json
        self.assertEqual((data["living"], data["kitchen"], data["humidity"]), ("On", "Unknown", "61 %"))
        self.failed_command = "KITCHEN_ON"
        r = self.client.post("/kitchen/on", headers=self.headers)
        self.assertEqual((r.status_code, r.json["kitchen"]), (409, "Unknown"))
        home.sensors = (0, 12, 55)
        self.assertEqual(home.phone_status()["temperature"], "--")

    def test_http(self):
        server = make_server("127.0.0.1", 0, self.app, request_handler=PhoneHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}/"
        for device in ("living", "master", "bedroom", "kitchen", "fan", "lights"):
            for state in ("on", "off"):
                req = Request(base+device+"/"+state, data=b"", headers=self.headers)
                with urlopen(req, timeout=3) as response:
                    data = json.load(response)
                self.assertEqual(data["living" if device == "lights" else device], state.title())
                target = "all" if device == "lights" else device
                self.assertEqual(self.sent[-1], f"{target}_{state}".upper())
        with urlopen(Request(base+"everything/off", data=b"", headers=self.headers), timeout=3):
            self.assertEqual(self.sent[-2:], ["ALL_OFF", "FAN_OFF"])
        with urlopen(Request(base+"status", headers=self.headers), timeout=3) as response:
            self.assertEqual(json.load(response)["fan"], "Off")
