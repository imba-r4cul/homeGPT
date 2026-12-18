"""Optional HomeGPT V4 audio bridge. No serial or microphone access at import."""
import audioop
from collections import deque
import queue
import threading
import time


def require_v4(port):
    """V3 ignores V4?; never send it the new binary MUSIC packets."""
    for _ in range(3):
        port.write(b"V4?\n")
        deadline = time.monotonic() + .7
        while time.monotonic() < deadline:
            line = port.readline().strip()
            if line == b"HOMEGPT_V4_READY":
                return
            if line == b"ERROR:AUDIO":
                raise SystemExit("ESP32 audio initialization failed. V4 playback disabled.")
            if not line:
                break
    raise SystemExit("V4 handshake missing. For V3, use START_HOMEGPT.cmd --dual-mic.")


def reduce_echo(mic, reference):
    """Subtract a delayed, scaled copy only when it explains much of the input."""
    level = audioop.rms(mic, 2)
    if len(reference) < len(mic) or not level or not audioop.rms(reference, 2):
        return mic
    offset, _ = audioop.findfit(reference, mic)
    match = reference[2*offset:2*offset+len(mic)]
    if audioop.rms(match, 2) < 12:
        return mic
    scale = audioop.findfactor(mic, match)
    residual = audioop.add(mic, audioop.mul(match, 2, -scale), 2)
    return residual if audioop.rms(residual, 2) < .75 * level else mic


class HouseMic:
    """Turn five 10 ms serial packets into one local Vosk input block."""
    def __init__(self):
        self.lock = threading.Lock()
        self.history = deque(maxlen=25)
        self.blocks = None
        self.pending = bytearray()

    def playback(self, pcm):
        with self.lock:
            self.history.append(pcm)

    def receive(self, pcm):
        # Never do recognition or signal processing on the serial reader thread.
        with self.lock:
            if self.blocks is None:
                return
            self.pending.extend(pcm)
            if len(self.pending) == 1600:
                if self.blocks.full():
                    try:
                        self.blocks.get_nowait()
                    except queue.Empty:
                        pass
                self.blocks.put_nowait((bytes(self.pending), b"".join(self.history)))
                self.pending.clear()

    def frames(self, cancel):
        blocks = queue.Queue(maxsize=6)
        with self.lock:
            self.pending.clear()
            self.history.clear()
            self.blocks = blocks
        try:
            ready = False
            last = time.monotonic()
            while not cancel.is_set():
                try:
                    data, ref = blocks.get(timeout=.1)
                except queue.Empty:
                    if time.monotonic() - last > 2:
                        print("V4 mic stream missing. Hold the physical button to interrupt.")
                        last = time.monotonic()
                        ready = False
                    continue
                last = time.monotonic()
                if not ready:
                    print('V4 house mic receiving audio. Say "Badi" and wait for the beep.')
                    ready = True
                yield reduce_echo(data, ref)
        finally:
            with self.lock:
                if self.blocks is blocks:
                    self.blocks = None
                    self.pending.clear()
                    self.history.clear()
