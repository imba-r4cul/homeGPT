"""Offline music controls. No microphone is opened at import."""
import audioop
from collections import deque
from contextlib import contextmanager, closing
import ctypes as c
import json
import queue
from statistics import median
import threading
from badi_music import (GENRES, LEVELS, REQUEST_FOLDER, SHUFFLE_REQUESTS, Title, category_request,
                        VOLUME_PHRASES, is_selection, title_request,
                        SPOKEN_TITLES, command, title_key, tracks_in, volume_command)


class WaveFormat(c.Structure):
    _pack_ = 1
    _fields_ = [("tag", c.c_ushort), ("channels", c.c_ushort),
                ("rate", c.c_uint32), ("bytes_sec", c.c_uint32),
                ("align", c.c_ushort), ("bits", c.c_ushort), ("extra", c.c_ushort)]


class WaveHeader(c.Structure):
    _fields_ = [("data", c.c_void_p), ("size", c.c_uint32), ("used", c.c_uint32),
                ("user", c.c_size_t), ("flags", c.c_uint32), ("loops", c.c_uint32),
                ("next", c.c_void_p), ("reserved", c.c_size_t)]


def frames(cancel):
    """Read 50 ms PCM blocks from the Windows preferred recording device."""
    api = c.WinDLL("winmm.dll")
    handle = c.c_void_p()
    fmt = WaveFormat(1, 1, 16000, 32000, 2, 16, 0)
    size = c.sizeof(WaveHeader)
    buffers = [c.create_string_buffer(1600) for _ in range(12)]
    prepared = []

    def check(code):
        if code:
            raise OSError(f"Windows audio error {code}")

    # WAVE_MAPPER with WAVE_MAPPED_DEFAULT_COMMUNICATION_DEVICE deliberately
    # omitted: use the default recording input, not the communications override.
    check(api.waveInOpen(c.byref(handle), c.c_uint(-1), c.byref(fmt),
                         c.c_size_t(0), c.c_size_t(0), 0))
    try:
        for buf in buffers:
            header = WaveHeader(c.addressof(buf), len(buf))
            check(api.waveInPrepareHeader(handle, c.byref(header), size))
            prepared.append(header)
            check(api.waveInAddBuffer(handle, c.byref(header), size))
        check(api.waveInStart(handle))
        print('Music mic ready. Say "Badi" and wait for the beep, or say a music shortcut in one phrase.')
        while not cancel.is_set():
            for header in prepared:
                while not header.flags & 1:  # WHDR_DONE
                    if cancel.wait(.01):
                        return
                if cancel.is_set():
                    return
                data = c.string_at(header.data, header.used)
                header.used = 0
                check(api.waveInAddBuffer(handle, c.byref(header), size))
                yield data
    finally:
        api.waveInReset(handle)
        for header in prepared:
            api.waveInUnprepareHeader(handle, c.byref(header), size)
        api.waveInClose(handle)


NAMES = ("badi", "body", "baddie", "buddy")
CONTROLS = {"stop music": "stop", "stop the music": "stop",
            "pause music": "pause", "pause the music": "pause",
            "next song": "next", "previous song": "previous"}
RESUME = [f"{name} resume {noun}" for name in NAMES for noun in ("the music", "music")]
# Use one pronunciation for O. Including both "o" and "oh" splits Vosk's confidence.
GENRE_WORDS = (*GENRES, "oh p m", "relaxing", "calm", "studying")
CATEGORY_GRAMMAR = [f"{verb} {genre} {noun}" for genre in GENRE_WORDS
                    for verb, noun in (("play", "music"), ("play a", "song"),
                                       ("play an", "song"), ("play some", "music"),
                                       ("shuffle", "music"))]
CAT_PREFIXES = [f"{name} play" for name in NAMES] + [f"{name} shuffle" for name in NAMES]
CATEGORY_GRAMMAR += CAT_PREFIXES + ["play something relaxing", "play music for studying"]
CATEGORY_GRAMMAR += list(REQUEST_FOLDER) + ["let's listen to oh p m", "please"]
CATEGORY_GRAMMAR += [f"{name} {phrase}" for name in NAMES for phrase in SHUFFLE_REQUESTS]
CATEGORY_GRAMMAR += [f"{name} {start}" for name in NAMES for start in
                     ("i want to", "i feel", "i'm", "i am", "i need", "let's", "put on")]
GRAMMAR = json.dumps(list(NAMES) + [f"{name} {phrase}" for name in NAMES for phrase in
                      (*CONTROLS, *VOLUME_PHRASES, "set volume to",
                       "set the volume to")] +
                     [number + " percent" for number in LEVELS] +
                     CATEGORY_GRAMMAR + ["don't", "do not", "never", "play", "[unk]"])


def library_phrases(root, model, aliases=None):
    """Build the local shortcut vocabulary from MP3 filenames at startup."""
    phrases = set()
    aliases = aliases or {}
    for track in tracks_in(root):
        name = title_key(track.stem)
        if not name or len(name) > 180:
            continue
        spoken = SPOKEN_TITLES.get(name, name.replace("bituin ", "bit win "))
        variants = {spoken, spoken.replace("dougie", "doggy"), spoken.replace("nang", "ng")}
        variants.update(aliases.get(track.name.casefold(), ()))
        for variant in variants:
            if all(model.vosk_model_find_word(w) >= 0 for w in variant.split()):
                phrases.add("play " + variant)
    return sorted(phrases)


def recognize(result, paused=False, titles=()):
    # Homophones split the wake name's confidence. Require confident action words.
    words = result.get("result", [])
    text = result.get("text", "")
    name, _, request = text.partition(" ")
    if name not in NAMES or len(words) != len(text.split()):
        return None
    category = category_request(request)
    # "a" and "an" can sound alike and don't change the selected playlist.
    for index, (token, word) in enumerate(zip(request.split(), words[1:])):
        article = category is not None and index == 1 and token in ("a", "an")
        if not article and word.get("conf", 0) < .8:
            return None
    if request in SHUFFLE_REQUESTS:
        return "shuffle"
    if category and category.name in GENRES:
        return category
    if category and request in titles:
        return title_request(request)
    if titles and request.startswith("play ") and category is None:
        title = command(request, active=True)
        # Vosk can split a title into different words ("na" into "an a").
        # Let the player resolve near matches against the actual files.
        if isinstance(title, Title):
            return title
    if paused:
        return "resume" if text in RESUME else None
    if text in NAMES:
        # "buddy" also matches the song. Require separate foreground evidence below.
        # Vosk can split the same sound across "body" and "badi".
        threshold = .45 if text in ("body", "badi") else .85
        return "wake" if text != "buddy" and words[0].get("conf", 0) >= threshold else None
    if request in CONTROLS:
        return CONTROLS[request]
    if request.startswith("set ") and not request.endswith(" percent"):
        return None
    return volume_command(request)


class ShortWake:
    """Recheck a short foreground voice even when music keeps Vosk's turn open."""
    # Each block lasts 50 ms. Wait a second after the name so that a continued
    # phrase like "Badi, stop the music" stays with the regular decoder.
    GAP = 20
    WINDOW = GAP + 11

    def __init__(self, model):
        from vosk import KaldiRecognizer
        self.detector = KaldiRecognizer(model, 16000, GRAMMAR)
        self.detector.SetWords(True)
        self.audio = deque(maxlen=self.WINDOW + 3)
        self.levels = deque(maxlen=self.WINDOW + 13)

    def feed(self, frame):
        self.audio.append(frame)
        self.levels.append(audioop.rms(frame, 2))
        if len(self.levels) < self.WINDOW:
            return False
        levels = list(self.levels)
        tail = levels[-self.GAP:]
        voice = levels[-self.WINDOW:-self.GAP]
        floor = max(60, median(levels[:-self.WINDOW] or tail))
        peak = max(voice)
        if peak < 2.1 * floor or sum(x > 1.65 * floor for x in voice) < 2:
            return False
        if max(tail) > max(1.6 * floor, .45 * peak):
            return False
        clip = b"".join(self.audio)
        self.audio.clear()
        self.levels.clear()
        self.detector.Reset()
        self.detector.AcceptWaveform(clip)
        result = json.loads(self.detector.FinalResult())
        words = result.get("result", [])
        return (result.get("text") in NAMES and len(words) == 1 and
                words[0].get("conf", 0) >= .3)


@contextmanager
def listen(model, source=None, titles=()):
    cancel = threading.Event()
    requests = queue.SimpleQueue()
    label = "Laptop" if source is None else "House"

    def worker():
        try:
            from vosk import KaldiRecognizer
            grammar = json.dumps(json.loads(GRAMMAR) + list(titles)) if titles else GRAMMAR
            detector = KaldiRecognizer(model, 16000, grammar)
            detector.SetWords(True)
            short_wake = ShortWake(model)
            if cancel.is_set():
                return
            with closing((frames if source is None else source)(cancel)) as stream:
                for data in stream:
                    action = None
                    if detector.AcceptWaveform(data):
                        action = recognize(json.loads(detector.Result()), titles=titles)
                    if action is None and short_wake.feed(data):
                        action = "wake"
                    if action is not None:
                        if action == "wake":
                            print(f"{label} mic detected Badi. Pausing music for your request.")
                        requests.put(action)
                        if is_selection(action) or action in ("wake", "stop", "pause", "next", "previous"):
                            return
        except Exception as exc:
            print("Music mic unavailable:", type(exc).__name__, "| Use the talk button.")

    thread = threading.Thread(target=worker, name="music-mic", daemon=True)
    thread.start()
    try:
        yield requests
    finally:
        cancel.set()
        thread.join(timeout=1)
