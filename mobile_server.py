"""Private LAN controls for HomeGPT. Serial ports stay in racul.py."""
import ipaddress
import os
from pathlib import Path
import secrets
import socket
import threading

from homegpt_config import setting
from flask import Flask, request
from werkzeug.serving import make_server, WSGIRequestHandler


def private(address):
    ip = ipaddress.IPv4Address(address)
    return any(ip in ipaddress.ip_network(net) for net in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8"))


def lan_address():
    host = setting("HOMEGPT_HOST")
    if not host:
        # Route lookup only. No data is sent.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))
            host = sock.getsockname()[0]
    if not private(host):
        raise ValueError("Set HOMEGPT_HOST to the PC's private IPv4 address.")
    return host


def pairing_code():
    path = Path(os.environ["LOCALAPPDATA"]) / "HomeGPT" / "phone.key"
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_hex(8), encoding="ascii")
    key = path.read_text(encoding="ascii").strip()
    if len(key) != 16 or any(c not in "0123456789abcdef" for c in key):
        raise ValueError("Invalid phone.key. Delete it and restart to pair again.")
    return key


def create_app(key, snapshot, control):
    app = Flask(__name__, static_folder=None)
    devices = dict(living="LIVING", kitchen="KITCHEN", bedroom="BEDROOM",
                   master="MASTER", fan="FAN", lights="ALL")
    routes = {(d, s): [name + "_" + s.upper()] for d, name in devices.items()
              for s in ("on", "off")}
    routes["everything", "off"] = ["ALL_OFF", "FAN_OFF"]

    @app.before_request
    def authenticate():
        token = request.headers.get("X-HomeGPT-Key", "")
        if (not private(request.remote_addr) or not token.isascii()
                or not secrets.compare_digest(token, key)):
            return {"message": "Check your pairing code"}, 401

    @app.after_request
    def no_cache(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/status")
    def status():
        return snapshot(request.args.get("since", ""))

    @app.post("/<device>/<state>")
    def change(device, state):
        commands = routes.get((device, state))
        if not commands:
            return {"message": "Unknown command"}, 404
        error = control(commands)
        return {**snapshot(request.args.get("since", "")), "message": error or "Confirmed"}, 409 if error else 200

    return app


class PhoneHandler(WSGIRequestHandler):
    timeout = 6

    def log_request(self, *args, **kwargs):
        pass  # Skip periodic polling logs.


def start(snapshot, control):
    host, key = lan_address(), pairing_code()
    server = make_server(host, 5000, create_app(key, snapshot, control),
                         request_handler=PhoneHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"HomeGPT phone | PC address: {host} | Pairing code: {key}")
    return server
