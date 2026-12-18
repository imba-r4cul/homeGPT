"""Windows audio and microphone selection for the standalone exhibit controller."""
import audioop
from contextlib import ExitStack, contextmanager
import ctypes as c
import queue
from statistics import median
import threading
import time

from music_mic import WaveFormat, WaveHeader, frames, listen
from v4_audio import HouseMic


class WindowsSpeaker:
    """Keep a bounded ring of 10 ms PCM buffers alive until WinMM releases them."""
    def __init__(self):
        self.api = c.WinDLL("winmm.dll")
        self.handle = c.c_void_p()
        self.size = c.sizeof(WaveHeader)
        self.ring = []
        self.index = 0
        fmt = WaveFormat(1, 1, 16000, 32000, 2, 16, 0)
        self.check(self.api.waveOutOpen(c.byref(self.handle), c.c_uint(-1), c.byref(fmt),
                                        c.c_size_t(0), c.c_size_t(0), 0))
        try:
            for _ in range(24):
                buf = c.create_string_buffer(320)
                header = WaveHeader(c.addressof(buf), len(buf))
                self.check(self.api.waveOutPrepareHeader(self.handle, c.byref(header), self.size))
                self.ring.append((buf, header))
        except BaseException:
            self.close()
            raise

    @staticmethod
    def check(result):
        if result:
            raise OSError(f"WinMM speaker error {result}")

    def write(self, pcm):
        buf, header = self.ring[self.index]
        if header.flags & 16:  # WHDR_INQUEUE. Never stall the ESP32 for a slow PC.
            return
        buf.raw = pcm
        self.check(self.api.waveOutWrite(self.handle, c.byref(header), self.size))
        self.index = (self.index + 1) % len(self.ring)

    def reset(self):
        self.api.waveOutReset(self.handle)

    def close(self):
        self.reset()
        for buf, header in self.ring:
            self.api.waveOutUnprepareHeader(self.handle, c.byref(header), self.size)
        self.api.waveOutClose(self.handle)


class Recording:
    """Measure sustained speech above each microphone's own ambient level."""
    def __init__(self, floor):
        self.floor = max(35, floor)
        self.data = bytearray()
        self.levels = []
        self.quiet = 0
        self.clipped = 0

    def add(self, frame):
        self.data.extend(frame)
        level = audioop.rms(frame, 2)
        if level > self.floor * 2.2:
            self.levels.append(level)
            self.clipped += audioop.max(frame, 2) >= 32760
            self.quiet = 0
        else:
            self.quiet += 1

    def score(self):
        if len(self.levels) < 15:
            return 0
        return median(self.levels) / self.floor * (1 - .8 * self.clipped / len(self.levels))


class MusicCommands:
    def __init__(self, sources):
        self.sources = sources
        self.last = None
        self.until = 0

    def get_nowait(self):
        for source in self.sources:
            try:
                command = source.get_nowait()
            except queue.Empty:
                continue
            now = time.monotonic()
            if now < self.until and source is not self.last:
                continue
            self.last, self.until = source, now + 1.2
            return command
        raise queue.Empty


class ExhibitAudio:
    def __init__(self, mode, stop, alarm, busy, recording, idle):
        self.mode = mode
        self.stop, self.alarm = stop, alarm
        self.busy, self.recording, self.idle = busy, recording, idle
        self.house, self.pc = HouseMic(), HouseMic()
        self.output = queue.Queue(18)
        self.mute_until = 0
        self.workers = []

    def start(self):
        for fn in [self.speaker] + ([] if self.mode == "house" else [self.capture]):
            worker = threading.Thread(target=fn, daemon=True)
            self.workers.append(worker)
            worker.start()

    def close(self):
        self.stop.set()
        for worker in self.workers:
            worker.join(timeout=1)

    def mirror(self, frame, music=False):
        if music:
            self.pc.playback(frame)
        else:
            self.mute_until = time.monotonic() + .14
        try:
            self.output.put_nowait(frame)
        except queue.Full:
            pass

    def speaker(self):
        tone = (b"\x28\x23" * 8 + b"\xd8\xdc" * 8) * 10
        try:
            with ExitStack() as stack:
                speaker = WindowsSpeaker()
                stack.callback(speaker.close)
                print("Windows speaker ready.")
                while not self.stop.is_set():
                    if self.alarm.is_set() or self.recording.is_set():
                        speaker.reset()
                        while not self.output.empty():
                            self.output.get_nowait()
                        tick = 0
                        while self.alarm.is_set() and not self.stop.is_set():
                            if tick % 60 < 30:
                                speaker.write(tone)
                            tick += 1
                            self.stop.wait(.01)
                        if tick:
                            speaker.reset()
                            self.mute_until = time.monotonic() + .2
                        self.stop.wait(.01)
                        continue
                    try:
                        speaker.write(self.output.get(timeout=.03))
                    except queue.Empty:
                        pass
        except Exception as exc:
            print("Windows speaker unavailable. House speaker remains active.", exc)

    def capture(self):
        try:
            for block in frames(self.stop):
                if self.alarm.is_set() or self.recording.is_set() or time.monotonic() < self.mute_until:
                    continue
                for i in range(0, len(block) - 319, 320):
                    frame = block[i:i+320]
                    if self.busy.is_set():
                        self.pc.receive(frame)
                    else:
                        self.feed("laptop", frame)
            if self.stop.is_set():
                return
        except Exception as exc:
            print("Windows microphone error:", exc)
        self.mode = "house"
        print("Switched to the house microphone.")

    def feed(self, source, frame):
        if self.mode in ("auto", source) and not self.busy.is_set():
            try:
                self.idle.put_nowait((source, frame))
            except queue.Full:
                pass

    @contextmanager
    def music_listener(self, model, titles):
        with ExitStack() as stack:
            inputs = []
            for name, mic in (("laptop", self.pc), ("house", self.house)):
                if self.mode in ("auto", name):
                    inputs.append(stack.enter_context(listen(model, source=mic.frames, titles=titles)))
            yield MusicCommands(inputs)
