import audioop
import unittest
from array import array
from unittest.mock import Mock, patch
import racul as home


class SpeakerTests(unittest.TestCase):
    def test_windows_online_and_offline(self):
        api = Mock()
        with patch.object(home, "generate_speech", return_value=b"windows") as windows:
            for client in (api, None):
                with patch.object(home, "client", client):
                    self.assertEqual(home.reply_audio("Hello", home.generation), b"windows")
            self.assertEqual(windows.call_count, 2)
        self.assertEqual(api.mock_calls, [])

    def test_interrupted_reply_skips_synthesis(self):
        with patch.object(home, "generate_speech") as windows:
            self.assertEqual(home.reply_audio("Hello", home.generation-1), b"")
            windows.assert_not_called()

    def test_quiet_reply_and_silence(self):
        pcm = array("h", [900, -900] * 350).tobytes()
        loud = home.speaker_pcm(pcm, 100)
        self.assertGreater(audioop.rms(loud, 2), audioop.rms(pcm, 2))
        self.assertEqual(audioop.rms(home.speaker_pcm(pcm, 50), 2), audioop.rms(loud, 2)//2)
        for data in (b"", bytes(480)):
            self.assertEqual(home.speaker_pcm(data), data)

    def test_peak_at_block_edges_and_short_tail(self):
        for pos in (0, 159, 160, 161, 999):
            signal = array("h", [700]*1000)
            signal[pos] = -32768
            result = home.speaker_pcm(signal.tobytes(), 100)
            self.assertEqual(len(result), 2000)
            self.assertLessEqual(audioop.max(result, 2), 32000)

    def test_playback_packets(self):
        port = Mock()
        port.write.side_effect = lambda packet: home.play.put("PLAY_OK")
        raw = array("h", [300]*220).tobytes()
        with patch.object(home, "esp", port, create=True), patch.object(home, "generate_speech", return_value=raw):
            home.speak("Test reply", home.generation)
        expected = home.speaker_pcm(raw).ljust(640, b"\0")
        self.assertEqual([c.args[0] for c in port.write.call_args_list],
                         [b"PLAY\n"+expected[:320], b"PLAY\n"+expected[320:]])
        self.assertEqual(len(home.CUE), 320)
