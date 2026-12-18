"""Synthetic audio only. No device access."""
import queue
import threading
import unittest
from unittest.mock import Mock, patch

import exhibit_audio as audio
import racul_exhibit as controller


class ExhibitTests(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.idle = queue.Queue()
        self.audio = audio.ExhibitAudio("auto", self.stop, threading.Event(),
                                        threading.Event(), threading.Event(), self.idle)
        self.play = queue.Queue()
        self.esp = Mock()
        self.esp.write.side_effect = lambda packet: self.play.put("PLAY_OK")
        setup = patch.multiple(controller, create=True, esp=self.esp, uno=Mock(), exhibit=self.audio,
                               stop=self.stop, idle=self.idle, play=self.play, generation=0,
                               stream=queue.Queue(), last_end=(0, 0), follow_ticket=None)
        setup.start()
        self.addCleanup(setup.stop)

    def test_auto_single_wake_and_recording(self):
        for _ in range(10):
            self.audio.feed("house", bytes(320))
            self.audio.feed("laptop", bytes(320))
        def send(port, cmd):
            if cmd == "LISTEN_ON":
                for i in range(75):
                    self.audio.feed("house", b"\x00\x02"*160 if i < 20 else bytes(320))
                    self.audio.feed("laptop", b"\x00\x10"*160 if i < 20 else bytes(320))
        factory = Mock()
        factory.return_value.Result.return_value = '{"text":"badi"}'
        timer = threading.Timer(2, self.stop.set)
        timer.start()
        try:
            with patch.object(controller, "send", send), patch.object(
                    controller, "finish", side_effect=lambda *_: self.stop.set()) as finish:
                controller.wake_loop(None, factory)
                finish.assert_called_once()
                self.assertTrue(finish.call_args.args[1].startswith(b"\x00\x10"*160))
        finally:
            timer.cancel()
        self.assertEqual(self.esp.write.call_count, 8)
        self.assertEqual(self.audio.output.qsize(), 8)

    def test_manual_and_fallback(self):
        self.audio.mode = "laptop"
        self.audio.feed("house", bytes(320))
        self.assertTrue(self.idle.empty())
        with patch.object(audio, "frames", side_effect=OSError("unavailable")):
            self.audio.capture()
        self.audio.feed("laptop", bytes(320))
        self.audio.feed("house", bytes(320))
        self.assertEqual(self.idle.get_nowait()[0], "house")

    def test_mirror_speech_and_music(self):
        with patch.object(controller, "reply_audio", return_value=b"\x20\x02"*170):
            controller.speak("Test", 0)
        for call in self.esp.write.call_args_list:
            self.assertEqual(call.args[0], b"PLAY\n" + self.audio.output.get_nowait())
        player = Mock(volume=50)
        player.handle.side_effect = lambda text, send, *args, **opts: send(b"\x20\x02"*160)
        with patch.object(controller, "house_music", self.audio.house), patch.object(controller, "chat"):
            controller.handle_music(player, "play music", 0)
        self.assertEqual(self.esp.write.call_args.args[0], b"MUSIC\n" + self.audio.output.get_nowait())

    def test_duplicate_volume(self):
        a, b = queue.Queue(), queue.Queue()
        a.put("lower")
        b.put("lower")
        requests = audio.MusicCommands([a, b])
        self.assertEqual(requests.get_nowait(), "lower")
        with self.assertRaises(queue.Empty):
            requests.get_nowait()

    def test_windows_buffer_lifetime(self):
        api = Mock()
        for name in ("waveOutOpen", "waveOutPrepareHeader", "waveOutWrite"):
            getattr(api, name).return_value = 0
        with patch.object(audio.c, "WinDLL", return_value=api):
            speaker = audio.WindowsSpeaker()
            speaker.write(controller.CUE)
            self.assertEqual(speaker.ring[0][0].raw, controller.CUE)
            speaker.close()
        self.assertEqual(api.waveOutUnprepareHeader.call_count, 24)
        api.waveOutClose.assert_called_once()
