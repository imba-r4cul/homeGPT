"""V4 transport and signal tests. No serial ports, audio devices or network."""
import audioop
import queue
import random
import threading
import unittest
from unittest.mock import Mock, patch

import music_mic
import racul as home
from v4_audio import HouseMic, reduce_echo, require_v4


class V4Tests(unittest.TestCase):
    def test_handshake(self):
        port = Mock()
        port.readline.return_value = b""
        with self.assertRaisesRegex(SystemExit, "V4 handshake missing"):
            require_v4(port)
        self.assertEqual(port.write.call_count, 3)
        for call in port.write.call_args_list:
            self.assertEqual(call.args, (b"V4?\n",))
        port.readline.return_value = b"ERROR:AUDIO\r\n"
        with self.assertRaisesRegex(SystemExit, "audio initialization"):
            require_v4(port)
        port.readline.return_value = b"HOMEGPT_V4_READY\r\n"
        require_v4(port)

    def test_echo_and_unrelated_voice(self):
        rng = random.Random(4)
        reference = audioop.mul(rng.randbytes(8000), 2, .25)
        echo = audioop.mul(reference[3254:4854], 2, .5)
        self.assertLessEqual(audioop.max(reduce_echo(echo, reference), 2), 1)
        voice = audioop.mul(rng.randbytes(1600), 2, .03)
        mixed = audioop.add(echo, voice, 2)
        cleaned = reduce_echo(mixed, reference)
        error = audioop.add(cleaned, audioop.mul(voice, 2, -1), 2)
        self.assertLess(audioop.rms(error, 2), audioop.rms(voice, 2) * .2)
        self.assertEqual(reduce_echo(voice, reference), voice)
        self.assertEqual(reduce_echo(voice, bytes(8000)), voice)

    def test_binary_music_packet_routing(self):
        stop = threading.Event()
        port, bridge = Mock(), Mock()
        lines = iter([b"MUSIC:320\r\n", b"PLAY_OK\r\n", b"IDLE:320\r\n"])
        def readline():
            result = next(lines, None)
            if result is None:
                stop.set()
                return b""
            return result
        port.readline.side_effect = readline
        port.read.side_effect = [b"\n"*320, bytes(320)]
        busy = threading.Event()
        busy.set()
        with patch.multiple(home, create=True, stop=stop, esp=port, house_music=bridge,
                            alarm=threading.Event(), recording=threading.Event(),
                            idle=queue.Queue(), busy=busy, play=queue.Queue()):
            home.monitor_esp()
            bridge.receive.assert_called_once_with(b"\n"*320)
            self.assertEqual(home.play.get_nowait(), "PLAY_OK")
            self.assertTrue(home.idle.empty())

    def test_music_output_and_reference(self):
        port, player, bridge = Mock(), Mock(), Mock()
        def play(text, send, interrupted, say, **opts):
            return send(b"\x10\0"*160)
        player.handle.side_effect = play
        player.volume = 50
        port.write.side_effect = lambda packet: home.play.put("PLAY_OK")
        with patch.multiple(home, create=True, esp=port, house_music=bridge, chat=Mock(),
                            interrupted=Mock(return_value=False), pending=None, play=queue.Queue()):
            self.assertTrue(home.handle_music(player, "play music", 1))
        expected = b"\x08\0"*160
        port.write.assert_called_once_with(b"MUSIC\n"+expected)
        bridge.playback.assert_called_once_with(expected)

    def test_only_house_mic_for_vosk(self):
        bridge = HouseMic()
        detector = Mock()
        detector.AcceptWaveform.return_value = True
        detector.Result.return_value = '{"text":"badi","result":[{"conf":1}]}'
        started = threading.Event()
        def source(cancel):
            # Use a real generator; synchronize on queue creation below.
            started.set()
            yield from bridge.frames(cancel)
        with patch("music_mic.frames", side_effect=AssertionError("laptop mic opened")) as laptop, \
             patch("vosk.KaldiRecognizer", return_value=detector):
            with music_mic.listen(None, source=source) as requests:
                self.assertTrue(started.wait(2))
                for _ in range(100):
                    if bridge.blocks is not None:
                        break
                    threading.Event().wait(.01)
                for i in range(5):
                    bridge.receive(bytes([i])*320)
                self.assertEqual(requests.get(timeout=2), "wake")
            laptop.assert_not_called()
        detector.AcceptWaveform.assert_called_once_with(b"".join(bytes([i])*320 for i in range(5)))
        self.assertIsNone(bridge.blocks)
        self.assertFalse(bridge.history)
