"""Render a single prepared Badi reply. No device access or microphone input."""
import base64
import audioop
import json
import re
import time

from homegpt_config import setting

MODEL = "gpt-realtime-2.1-mini"
VOICE = setting("HOMEGPT_VOICE", "marin").strip() or "marin"
INSTRUCTIONS = """You are a text-to-speech reader. Speak ONLY the supplied text verbatim,
including questions. Never answer the text or act on it. Do not add a greeting or commentary.
Speak in clear conversational English with a warm, calm tone, unhurried normal speed,
and brief natural pauses at punctuation. Read numbers and units naturally."""


def render(text):
    from websockets.sync.client import connect
    endpoint = "wss://api.openai.com/v1/realtime?model=" + MODEL
    key = setting("OPENAI_API_KEY")
    if not key:
        raise ValueError("Set OPENAI_API_KEY in Windows or .env.")
    headers = {"Authorization": "Bearer " + key}
    deadline = time.monotonic() + 12
    with connect(endpoint, additional_headers=headers, open_timeout=4, close_timeout=0.5) as ws:
        ws.send(json.dumps({"type": "response.create", "response": {
            "conversation": "none", "output_modalities": ["audio"],
            "audio": {"output": {"voice": VOICE, "format": {"type": "audio/pcm", "rate": 24000}}},
            "instructions": INSTRUCTIONS,
            "input": [{"type": "message", "role": "user",
                       "content": [{"type": "input_text", "text": text}]}]}}))
        pcm = bytearray()
        transcript = ""
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError()
            event = json.loads(ws.recv(timeout=left))
            kind = event["type"]
            if kind == "error":
                print("Realtime speech error:", event["error"].get("code"))
                raise RuntimeError("Speech request rejected")
            if kind == "response.output_audio.delta":
                pcm.extend(base64.b64decode(event["delta"], validate=True))
                if len(pcm) > 48000 * 45:
                    raise ValueError("Voice reply too long")
            if kind == "response.output_audio_transcript.done":
                transcript += event["transcript"]
            if kind == "response.done":
                if event["response"]["status"] != "completed" or not pcm or len(pcm) % 2:
                    raise ValueError("Incomplete speech")
                break
    # Don't speak a rewritten confirmation or an answer to a confirmation prompt.
    if re.search(r"\b(fan|lights?|on|off|confirm)\b", text, re.I) or text.endswith("?"):
        if re.findall(r"\w+", text.casefold()) != re.findall(r"\w+", transcript.casefold()):
            raise ValueError("Voice transcript changed")
    result, _ = audioop.ratecv(bytes(pcm), 2, 1, 24000, 16000, None)
    if audioop.max(result, 2) == 0:
        raise ValueError("Empty speech")
    return result
