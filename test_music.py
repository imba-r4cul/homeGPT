"""Music controller tests use fake serial responses and no physical devices."""
import queue
import json
from contextlib import contextmanager
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import racul as home
import music_mic
from badi_music import Category, Player, Title


class MusicTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.player = Player(self.root)
        self.board = Mock()
        self.board.write.side_effect = lambda data: home.play.put("PLAY_OK")
        setup = patch.multiple(home, create=True, esp=self.board,
                               play=queue.Queue(), alarm=threading.Event(),
                               recording=threading.Event(), speak=Mock(), pending=None,
                               chat=Mock(), generation=7, SPEAKER_VOLUME=100)
        setup.start()
        self.addCleanup(setup.stop)
        decoder = patch("badi_music.decode", return_value=b"\x10\x00"*161)
        self.decode = decoder.start()
        self.addCleanup(decoder.stop)

    def say(self, text):
        return home.handle_music(self.player, text, 7)

    @patch("badi_music.time.monotonic", return_value=0)
    def test_lcd_scroll_volume_and_stop(self, clock):
        lcd = self.player.lcd
        with lcd.playback(Path("Téach_Me_How_to_Dougie.mp3"), 32000 * 184, 0):
            self.assertEqual(lcd.message(), "MP:Teach Me How to Now Playing     ")
            clock.return_value = 2
            self.assertEqual(lcd.message(), "MP:each Me How to DPLAY 00:00/03:04")
            self.player.adjust_volume(50)
            self.assertEqual(lcd.message(), "MP:Music Vol: 50%  ########--------")
            clock.return_value = 4
            self.assertTrue(lcd.message().endswith("PLAY 00:00/03:04"))
        self.say("stop the music")
        self.assertEqual(lcd.message(), "MP:OFF")
        self.assertIsNone(lcd.message())

    @patch("badi_music.time.monotonic", return_value=0)
    def test_lcd_progress_freezes_on_failed_frame_then_resumes(self, clock):
        player = self.player
        player.tracks = [self.root/"Iris.mp3"]
        player.pcm = bytes(64000)
        player.stream(lambda chunk: player.offset < 32000, lambda: False, Mock())
        self.assertEqual(player.lcd.message()[19:].strip(), "Paused")
        clock.return_value = 30
        self.assertEqual(player.lcd.message()[19:], "II   00:01/00:02")
        def accept(chunk):
            self.assertEqual(player.lcd.message()[19:].strip(), "Resuming")
            return True
        player.handle("resume music", accept, lambda: False, Mock())
        self.assertEqual(player.lcd.message(), "MP:OFF")

    def test_lcd_only_on_capable_uno_without_alarm(self):
        uno = Mock()
        report = b"TEMP:26,HUM:72,FAN:0,IR:0,ALERT:0"
        lines = iter([report, report[:-1] + b"1,LCD:1", b"ALERT:OFF", report + b",LCD:1"])
        stop = threading.Event()
        def read():
            line = next(lines, b"")
            if not line:
                stop.set()
            return line
        uno.readline.side_effect = read
        lcd = self.player.lcd
        with patch.multiple(home, uno=uno, stop=stop, sensors=None,
                            device_state={}, record_ir=Mock()), \
                lcd.playback(Path("🎵\nFAN_ON.mp3"), 32000, 0):
            home.monitor_uno(lcd)
        uno.write.assert_called_once_with(b"MP:FAN ON          Now Playing     \n")
        self.assertEqual([call.args[0] for call in self.board.write.call_args_list],
                         [b"ALERT_ON\n", b"ALERT_OFF\n"])

    def test_no_accidental_activation(self):
        for text in ("turn on the fan", "stop", "don't play music", "play music and turn on lights"):
            self.assertFalse(self.say(text))
        self.assertTrue(self.say("Badi, play some music."))
        home.speak.assert_called_once()
        self.board.write.assert_not_called()

    def test_folder_selection(self):
        for folder in ("Disco", "OPM", "calming", "jazz_club"):
            (self.root/folder).mkdir()
            (self.root/folder/"song.mp3").touch()
        (self.root/"unassigned.mp3").touch()
        for phrase, folder in [("Badi, play disco music", "Disco"),
                               ("Play a OPM song", "OPM"), ("Play an O.P.M. song", "OPM"),
                               ("play something relaxing", "calming"),
                               ("shuffle jazz club music", "jazz_club")]:
            self.decode.reset_mock()
            self.assertTrue(self.say(phrase))
            self.decode.assert_called_once_with(self.root/folder/"song.mp3")
        for phrase in ("don't play disco music", "play disco and turn on lights",
                       "play ../disco music", "play disco music and opm music"):
            self.assertFalse(self.say(phrase))
        self.decode.reset_mock()
        self.say("play music")
        self.assertEqual(self.decode.call_count, 5)

    def music_api(self):
        api = Mock()
        setup = patch.multiple(home, client=api, connection=Mock(), process=Mock())
        setup.start()
        self.addCleanup(setup.stop)
        create = api.responses.create
        create.return_value.status = "completed"
        return create

    def test_hybrid_selection(self):
        create = self.music_api()
        for text, action, folder in [
            ("Play something that makes me dance", "dance", "dance"),
            ("Give me something to help me sleep", "calming", "calming"),
            ("I want to hear Filipino songs", "opm", "opm"),
            ("Put on some unplugged music", "acoustic", "acoustic"),
        ]:
            track = self.root/folder/"private name.mp3"
            track.parent.mkdir()
            track.touch()
            create.return_value.output_text = json.dumps(dict(action=action, title="", percent=None))
            self.decode.reset_mock()
            home.dispatch_voice(self.player, text, 7, True)
            self.decode.assert_called_once_with(track)
            opts = create.call_args.kwargs
            self.assertEqual(opts["input"], text.lower())
            self.assertEqual(opts["model"], home.command_model())
            self.assertFalse(opts["store"])
            self.assertNotIn("private name", str(opts))
        create.return_value.output_text = json.dumps(dict(action="shuffle", title="", percent=None))
        self.decode.reset_mock()
        with patch("badi_music.random.shuffle") as shuffle:
            home.dispatch_voice(self.player, "You decide what to play", 7, True)
            shuffle.assert_called_once()
        self.assertEqual(self.decode.call_count, 4)
        home.process.assert_not_called()

    def test_hybrid_title_and_invalid_replies(self):
        create = self.music_api()
        song = self.root/"Iris.mp3"
        song.touch()
        create.return_value.output_text = json.dumps(dict(action="title", title="Iris", percent=None))
        home.dispatch_voice(self.player, "Could you put on Iris for me", 7, True)
        self.decode.assert_called_once_with(song)
        self.decode.reset_mock()
        for reply in ("bad json", '{"action":"FAN_ON","title":"","percent":null}',
                      '{"action":"title","title":"Iris","percent":null}',
                      '{"action":"title","title":"Missing","percent":null}'):
            create.return_value.output_text = reply
            home.dispatch_voice(self.player, "Play the missing tune", 7, True)
        create.side_effect = TimeoutError()
        home.dispatch_voice(self.player, "Play an unknown tune", 7, True)
        self.decode.assert_not_called()
        home.process.assert_not_called()
        self.assertIn("couldn't find", home.speak.call_args.args[0])

    def test_hybrid_local_first_offline_and_interruption(self):
        create = self.music_api()
        (self.root/"Iris.mp3").touch()
        for text in ("play Iris", "play any song", "stop music", "turn off the fan",
                     "don't play music", "what time is it"):
            home.dispatch_voice(self.player, text, 7, True)
        home.dispatch_voice(self.player, "play something to help me sleep", 7, False)
        home.connection.available.return_value = False
        home.dispatch_voice(self.player, "play something to help me sleep", 7, True)
        create.assert_not_called()
        home.connection.available.return_value = True
        self.decode.reset_mock()
        def interrupt(**kwargs):
            home.alarm.set()
            return Mock(status="completed", output_text='{"action":"shuffle","title":"","percent":null}')
        create.side_effect = interrupt
        home.dispatch_voice(self.player, "you decide what to play", 7, True)
        create.assert_called_once()
        self.decode.assert_not_called()

    def test_alias_shortcuts_and_artist_skip_ai(self):
        folder = self.root/"music"
        folder.mkdir()
        track = folder/"Iris by Goo Goo Dolls.mp3"
        track.touch()
        (folder/"other.mp3").touch()
        (self.root/"music_aliases.json").write_text(json.dumps({
            track.name: ["Iris", "Goo Goo Dolls", "Snow Music"],
            "deleted.mp3": ["missing artist"]}))
        player = Player(folder)
        model = Mock()
        model.vosk_model_find_word.return_value = 1
        titles = music_mic.library_phrases(folder, model, player.aliases)
        self.assertNotIn("play missing artist", titles)
        create = self.music_api()
        for phrase in ("play iris", "play goo goo dolls", "play snow music"):
            self.assertIn(phrase, titles)
            text = "badi " + phrase
            result = {"text": text, "result": [{"conf": 1}]*len(text.split())}
            for paused in (True, False):
                self.assertIsInstance(music_mic.recognize(result, paused, titles), Title)
        for text in ("play Iris", "play something by Goo Goo Dolls", "Badi, play snow music"):
            self.decode.reset_mock()
            home.dispatch_voice(player, text, 7, True)
            self.assertEqual([c.args[0] for c in self.decode.call_args_list], [track, folder/"other.mp3"])
        create.assert_not_called()
        home.process.assert_not_called()

    def test_alias_conflict_prefers_filename_and_preserves_playlist(self):
        a, b = self.root/"one.mp3", self.root/"two.mp3"
        a.touch()
        b.touch()
        self.player.aliases = {a.name: {"shared", "two"}, b.name: {"shared"}}
        create = self.music_api()
        self.controls(["pause"])
        home.dispatch_voice(self.player, "play two", 7, True)
        home.dispatch_voice(self.player, "play shared", 7, True)
        self.assertEqual(self.player.tracks, [b, a])
        self.assertIn("Several songs", home.speak.call_args.args[0])
        create.assert_not_called()

    def test_title_request_stays_local(self):
        song = self.root/"dance"/"Teach Me How to Dougie.mp3"
        song.parent.mkdir()
        song.touch()
        (self.root/"other.mp3").touch()
        for request in ("Badi, play Teach Me How to Dougie!",
                        "Play Teach Me How to Doggy", "Play the song Teach Me How to Dougy"):
            self.decode.reset_mock()
            with patch.object(home, "process") as chat:
                home.dispatch_voice(self.player, request, 7, True)
                chat.assert_not_called()
            self.assertEqual([c.args[0] for c in self.decode.call_args_list],
                             [song, self.root/"other.mp3"])

    def test_title_navigation_across_folders(self):
        songs = [self.root/path for path in ("acoustic/A.mp3", "dance/Iris.mp3", "opm/Z.mp3")]
        for song in songs:
            song.parent.mkdir()
            song.touch()
        self.player.volume = 30
        self.controls(["previous", "next", "next", "pause"])
        self.say("play Iris")
        self.assertEqual([c.args[0] for c in self.decode.call_args_list],
                         [songs[1], songs[0], songs[1], songs[2]])
        self.assertEqual(self.player.volume, 30)
        self.decode.reset_mock()
        self.say("play Z")
        self.assertEqual([c.args[0] for c in self.decode.call_args_list],
                         [songs[2], songs[0], songs[1]])
        self.assertFalse(self.player.tracks)

    def test_exact_title_wins_and_ambiguity_preserves_pause(self):
        for folder in ("one", "two"):
            (self.root/folder).mkdir()
            (self.root/folder/"Iris.mp3").touch()
        first = self.root/"Teach Me How to Dougie.mp3"
        second = self.root/"Teach Me How to Doggy.mp3"
        first.touch()
        second.touch()
        self.controls(["pause"])
        self.say("play teach me how to doggy")
        for phrase in ("play Iris", "play Teach Me How to Doggi", "play nonexistent title",
                       "play Teach Me How to Dance", "play irs"):
            self.assertTrue(self.say(phrase))
            self.assertEqual(self.player.tracks[self.player.index], second)
            self.assertEqual(len(self.player.tracks), 4)
            self.assertEqual(self.player.offset, 320)
        self.decode.assert_called_once_with(second)
        self.assertTrue(any("Several songs" in c.args[0] for c in home.speak.call_args_list))

    def test_spoken_titles_in_both_listeners(self):
        (self.root/"Teach Me How to Dougie.mp3").touch()
        model = Mock()
        model.vosk_model_find_word.return_value = 1
        titles = music_mic.library_phrases(self.root, model)
        self.assertIn("play teach me how to dougie", titles)
        text = "baddie play teach me how to doggy"
        result = {"text": text, "result": [{"conf": 1}]*len(text.split())}
        for paused in (True, False):
            action = music_mic.recognize(result, paused, titles)
            self.assertEqual(action, Title("teach me how to doggy"))
        (self.root/"Iris.mp3").touch()
        self.controls([action, "pause"])
        self.say("play Iris")
        self.assertEqual(self.player.tracks, [self.root/"Teach Me How to Dougie.mp3",
                                              self.root/"Iris.mp3"])
        self.assertEqual(self.player.offset, 320)

    def test_title_normalization_and_guardrails(self):
        for name, request in [("bituin nang mindanao.mp3", "Play Bituin Ng Mindanao"),
                              ("bituin nang mindanao.mp3", "play bit win ng mindanao"),
                              ("Na_Para-Bang.MP3", "play an a para bang"),
                              ("ikaw mahal parin.mp3", "play ikaw mahal pa rin"),
                              ("ikaw mahal parin.mp3", "play i cow mahal pa rin"),
                              ("calm2.mp3", "play calm two")]:
            path = self.root/name
            path.touch()
            self.decode.reset_mock()
            self.say(request)
            self.assertEqual(self.decode.call_args_list[0].args[0], path)
        for phrase in ("don't play iris", "play ../../iris", "play [unk]", "play iris and turn on lights"):
            self.assertFalse(self.say(phrase))

    def test_switch_category_while_playing_and_skip(self):
        for path in ["disco/1.mp3", "opm/1.mp3", "opm/album/2.mp3", "other.mp3"]:
            (self.root/path).parent.mkdir(parents=True, exist_ok=True)
            (self.root/path).touch()
        self.controls([Category("opm"), "next", "previous", "pause"])
        self.say("play disco music")
        self.assertEqual([c.args[0].relative_to(self.root).as_posix()
                          for c in self.decode.call_args_list],
                         ["disco/1.mp3", "opm/1.mp3", "opm/album/2.mp3", "opm/1.mp3"])
        self.assertEqual(len(self.player.tracks), 2)
        self.assertEqual(self.player.offset, 320)

    def test_conversational_folders_from_idle_and_during_music(self):
        groups = {
            "dance": ("I want to dance", "Let's dance", "Let's party", "Play dance music",
                      "Play something upbeat", "Play upbeat music", "I wanna dance"),
            "calming": ("I want to relax", "I’m stressed", "Play something peaceful"),
            "opm": ("Play Filipino music", "Play a local song", "Let's listen to O P M"),
            "acoustic": ("Play some guitar music", "Play something acoustic"),
        }
        for folder in (*groups, "disco"):
            (self.root/folder).mkdir()
            (self.root/folder/"one.mp3").touch()
        for folder, phrases in groups.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    text = home.normalize_phrase(f"Badi, {phrase}!")
                    result = {"text": text, "result": [{"conf": 1}]*len(text.split())}
                    for paused in (True, False):
                        self.assertEqual(music_mic.recognize(result, paused), Category(folder))
                    self.decode.reset_mock()
                    self.assertTrue(self.say(text))
                    self.decode.assert_called_once_with(self.root/folder/"one.mp3")

    @patch("badi_music.random.shuffle", side_effect=lambda tracks: tracks.reverse())
    def test_whole_library_shortcuts(self, shuffle):
        songs = [self.root/folder/"one.mp3" for folder in ("acoustic", "calming", "dance", "opm")]
        for song in songs:
            song.parent.mkdir()
            song.touch()
        for request in ("play any music", "play any song", "play something",
                        "play a random song", "surprise me with some music", "play whatever you want"):
            with self.subTest(request=request):
                text = "badi " + request
                self.assertIn(text, music_mic.CATEGORY_GRAMMAR)
                result = {"text": text, "result": [{"conf": 1} for _ in text.split()]}
                for paused in (True, False):
                    self.assertEqual(music_mic.recognize(result, paused), "shuffle")
                shuffle.reset_mock()
                self.decode.reset_mock()
                self.assertTrue(self.say(request))
                shuffle.assert_called_once()
                self.assertEqual([call.args[0] for call in self.decode.call_args_list], songs[::-1])
        self.controls(["shuffle", "pause"])
        self.say("play dance music")
        self.assertEqual(self.player.tracks, songs[::-1])
        self.assertEqual(self.player.volume, 50)

    def test_conversation_does_not_start_unrequested_playback(self):
        for phrase in ("I don't want to dance", "Do you want to dance?",
                       "I want to dance and turn off the lights", "Why am I stressed?",
                       "Don't play Filipino music", "Who invented guitar music?",
                       "Don't play any music", "Please don't play something"):
            self.assertFalse(self.say(phrase), phrase)
        self.decode.assert_not_called()
        self.board.write.assert_not_called()

    def test_dance_disco_fallback_and_preference(self):
        dance = self.root/"dance"/"new.mp3"
        disco = self.root/"disco"/"other.mp3"
        for track in (dance, disco):
            track.parent.mkdir()
        dance.touch()
        for phrase in ("play disco music", "shuffle dance music", "I want to dance"):
            self.say(phrase)
            self.decode.assert_called_with(dance)
        disco.touch()
        self.say("play disco music")
        self.decode.assert_called_with(disco)
        self.say("I want to dance")
        self.decode.assert_called_with(dance)

    def test_switch_to_disco_mid_song_by_voice(self):
        for name in ("acoustic", "disco"):
            (self.root/name).mkdir()
            (self.root/name/"one.mp3").touch()
        text = "baddie i want to dance"
        control = music_mic.recognize({"text": text, "result": [{"conf": 1}]*5})
        self.controls([control, "pause"])
        self.player.volume = 30
        self.say("play acoustic music")
        self.assertEqual(self.player.tracks, [self.root/"disco"/"one.mp3"])
        self.assertEqual(self.player.volume, 30)

    def test_empty_folder_does_not_replace_playlist(self):
        (self.root/"party").mkdir()
        (self.root/"iris.mp3").touch()
        self.controls(["pause"])
        self.say("play music")
        self.assertTrue(self.say("play party music"))
        self.assertEqual(self.player.tracks, [self.root/"iris.mp3"])
        self.assertEqual(self.player.offset, 320)
        self.decode.assert_called_once()
        self.assertIn("party", home.speak.call_args.args[0])

    def test_category_shortcuts(self):
        result = {"text": "baddie play a oh p m song",
                  "result": [{"conf": n} for n in (1, 1, .72, 1, 1, 1, 1)]}
        for paused in (True, False):
            self.assertEqual(music_mic.recognize(result, paused), Category("opm"))
        result["result"][1]["conf"] = .3
        self.assertIsNone(music_mic.recognize(result))
        self.assertIsNone(music_mic.recognize({"text":"play disco music",
                                               "result":[{"conf":1}]*3}))

    def test_frames_and_playlist(self):
        for name in ("b.mp3", "a.mp3", "notes.txt"):
            (self.root / name).touch()
        self.assertTrue(self.say("play music"))
        self.assertEqual([c.args[0].name for c in self.decode.call_args_list], ["a.mp3", "b.mp3"])
        self.assertEqual(self.board.write.call_count, 4)
        self.assertEqual(self.board.write.call_args_list[0].args[0], b"PLAY\n"+b"\x08\0"*160)
        self.assertEqual(self.board.write.call_args.args[0], b"PLAY\n\x08"+bytes(319))
        self.assertFalse(self.player.tracks)

    def test_button_pauses_then_resume_at_next_frame(self):
        (self.root/"test.mp3").touch()
        def press(data):
            home.play.put("PLAY_OK")
            home.recording.set()
        self.board.write.side_effect = press
        self.say("play a music")
        self.assertEqual(self.player.offset, 320)
        home.recording.clear()
        self.say("pause music")
        self.board.write.assert_called_once()
        self.say("resume music")
        self.assertEqual(self.board.write.call_count, 2)
        self.decode.assert_called_once()

    def test_alarm_and_stop(self):
        (self.root/"test.mp3").touch()
        def warn(data):
            home.alarm.set()
            home.play.put("PLAY_BUSY")
        self.board.write.side_effect = warn
        self.say("shuffle my playlist")
        self.say("resume music")
        self.board.write.assert_called_once()
        home.alarm.clear()
        self.say("stop music")
        self.assertFalse(self.player.tracks)
        self.assertIsNone(self.player.pcm)

    def test_next_after_failed_ack(self):
        for name in ("1.mp3", "2.mp3"):
            (self.root/name).touch()
        self.board.write.side_effect = lambda data: home.play.put("PLAY_ERROR")
        self.say("play music")
        self.assertEqual(self.player.offset, 0)
        self.say("next song")
        self.assertEqual(self.decode.call_args.args[0].name, "2.mp3")

    def test_corrupt_song(self):
        (self.root/"bad.mp3").touch()
        self.decode.side_effect = ValueError()
        self.say("play music")
        self.assertFalse(self.player.tracks)
        home.speak.assert_called_once()
        self.board.write.assert_not_called()

    def test_voice_stop_closes_listener_before_reply(self):
        (self.root/"one.mp3").touch()
        (self.root/"two.mp3").touch()
        requested = queue.SimpleQueue()
        closed = threading.Event()

        @contextmanager
        def listen():
            try:
                yield requested
            finally:
                closed.set()

        def request_stop(data):
            home.play.put("PLAY_OK")
            requested.put("stop")

        self.player.listen = listen
        self.board.write.side_effect = request_stop
        home.speak.side_effect = lambda *args: self.assertTrue(closed.is_set())
        self.say("play music")
        self.board.write.assert_called_once()
        self.decode.assert_called_once()
        self.assertFalse(self.player.tracks)
        self.assertIsNone(self.player.pcm)
        home.speak.assert_called_once_with("Music stopped.", 7)

    def test_alarm_preempts_voice_stop(self):
        (self.root/"song.mp3").touch()
        requested = queue.SimpleQueue()

        @contextmanager
        def listen():
            yield requested

        def warn(data):
            home.play.put("PLAY_OK")
            home.alarm.set()
            requested.put("stop")

        self.player.listen = listen
        self.board.write.side_effect = warn
        self.say("play music")
        self.board.write.assert_called_once()
        home.speak.assert_not_called()

    def test_local_stop_grammar(self):
        for phrase, expected in (("baddie stop the music", True), ("body stop music", True),
                                 ("stop the music", False), ("body don't stop music", False),
                                 ("badi stop the music please", False), ("body play music", False)):
            words = [{"conf": 1} for w in phrase.split()]
            result = {"text": phrase, "result": words}
            self.assertEqual(music_mic.recognize(result) == "stop", expected)
            words[-1]["conf"] = .4
            self.assertIsNone(music_mic.recognize(result))

    def controls(self, actions):
        requests = queue.SimpleQueue()
        @contextmanager
        def listen():
            yield requests
        self.player.listen = listen
        def write(packet):
            home.play.put("PLAY_OK")
            if actions:
                requests.put(actions.pop(0))
        self.board.write.side_effect = write

    def test_hybrid_volume_and_resume(self):
        create = self.music_api()
        self.player.tracks = [self.root/"Iris.mp3"]
        self.player.offset = 320
        with patch.object(self.player, "stream", return_value=None) as stream:
            for phrase, action, percent, expected in [
                ("The music is a little too loud", "lower", None, 30),
                ("I can barely hear the song", "increase", None, 70),
                ("Can you make the music a bit softer?", "lower", None, 30),
                ("Make it half as loud", "halve", None, 25),
                ("Bring it up to sixty percent", "set_volume", 60, 60),
                ("Bring the volume down to zero", "set_volume", 0, 0),
            ]:
                with self.subTest(phrase=phrase):
                    stream.reset_mock()
                    self.player.volume = 50
                    self.player.resume_after = 7
                    create.return_value.output_text = json.dumps(dict(action=action, title="", percent=percent))
                    home.dispatch_voice(self.player, phrase, 7, True)
                    self.assertEqual(self.player.volume, expected)
                    self.assertEqual(home.SPEAKER_VOLUME, 100)
                    self.assertEqual(self.player.offset, 320)
                    stream.assert_called_once()
        home.process.assert_not_called()

    def test_hybrid_volume_guards(self):
        create = self.music_api()
        self.player.tracks = [self.root/"Iris.mp3"]
        home.dispatch_voice(self.player, "Make it half as loud", 7, False)
        home.dispatch_voice(self.player, "Don't make it louder", 7, True)
        create.assert_not_called()
        for value in (-1, 101, None, True, "80"):
            create.return_value.output_text = json.dumps(dict(action="set_volume", title="", percent=value))
            home.dispatch_voice(self.player, "Change the music volume", 7, True)
            self.assertEqual(self.player.volume, 50)
        create.return_value.output_text = json.dumps(dict(action="increase", title="", percent=None))
        home.dispatch_voice(self.player, "Make your voice louder", 7, True)
        self.assertEqual(self.player.volume, 50)
        self.decode.assert_not_called()

    def test_volume_alternatives_without_gpt(self):
        create = self.music_api()
        for action, phrases in [
            ("lower", ("decrease the volume", "turn down the volume", "make it quieter",
                       "volume down", "turn the volume down", "decrease the music volume")),
            ("increase", ("turn up the volume", "make it louder", "volume up", "turn the volume up")),
        ]:
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    text = "badi " + phrase
                    self.assertIn(text, json.loads(music_mic.GRAMMAR))
                    result = {"text": text, "result": [{"conf": 1}]*len(text.split())}
                    self.assertEqual(music_mic.recognize(result), action)
                    self.player.volume = 50
                    home.dispatch_voice(self.player, phrase, 7, True)
                    self.assertEqual(self.player.volume, 30 if action == "lower" else 70)
                    self.assertEqual(home.SPEAKER_VOLUME, 100)
        create.assert_not_called()
        home.process.assert_not_called()
        self.assertFalse(self.say("don't decrease the volume"))

    def test_independent_live_volume(self):
        (self.root/"one.mp3").touch()
        home.SPEAKER_VOLUME = 13
        self.decode.return_value = b"\x64\0"*160*6
        self.controls(["lower", "increase", 50, 0, "increase"])
        self.say("play music")
        self.assertEqual([c.args[0][5] for c in self.board.write.call_args_list],
                         [50, 30, 50, 50, 0, 20])
        self.assertEqual(home.SPEAKER_VOLUME, 13)
        home.speak.assert_not_called()
        for phrase, value in [("set volume to 50%", 50), ("set volume to zero percent", 0),
                              ("lower the volume", 0), ("set the volume to ninety nine percent", 99),
                              ("increase the volume", 100)]:
            self.assertTrue(self.say(phrase))
            self.assertEqual(self.player.volume, value)
        self.assertFalse(self.say("set volume to 101%"))

    def test_standalone_music_wake(self):
        for name, confidence, expected in (("baddie", 1, "wake"), ("body", .5, "wake"),
                                           ("badi", .2, None), ("buddy", .78, None)):
            self.assertEqual(music_mic.recognize(
                {"text": name, "result": [{"conf": confidence}]}), expected)

    def test_foreground_name_recheck(self):
        # A close voice heard as "buddy" should work even if background
        # music prevents the continuous recognizer from ending its utterance.
        with patch("vosk.KaldiRecognizer") as decoder:
            decoder.return_value.FinalResult.return_value = json.dumps(
                {"text": "buddy", "result": [{"conf": .76}]})
            def trial(levels):
                wake = music_mic.ShortWake(None)
                return any(wake.feed(x.to_bytes(2, "little")*160) for x in levels)
            self.assertFalse(trial([800, 1000, 1200]*30))
            name = [800]*16 + [4000, 3500, 2500, 2000]
            self.assertFalse(trial(name + [800]*10 + [3500]*12))
            decoder.return_value.AcceptWaveform.assert_not_called()
            self.assertTrue(trial(name + [800]*24))
            decoder.return_value.FinalResult.return_value = json.dumps(
                {"text": "buddy stop the music", "result": [{"conf": 1}]*4})
            self.assertFalse(trial(name + [800]*24))

    def music_wake(self):
        (self.root/"one.mp3").touch()
        self.controls(["wake"])
        self.decode.return_value = b"\x10\0"*160 + b"\x20\0"*160
        self.say("play music")
        self.assertEqual(self.player.wake_from, 7)
        self.assertEqual(self.player.offset, 320)

    def test_laptop_wake_house_recording_light_and_resume(self):
        self.music_wake()
        stop, idle = threading.Event(), queue.Queue()
        for _ in range(10):
            idle.put(bytes(320))
        sent = []
        def send(port, cmd):
            sent.append(cmd)
            if cmd == "LISTEN_ON":
                for frame in [b"\x00\x10"*160]*20 + [bytes(320)]*48:
                    idle.put(frame)
            elif cmd == "KITCHEN_OFF":
                home.light.put(cmd)
        captured = []
        def finish(ticket, audio):
            captured.append((ticket, len(audio)))
            stop.set()
        detector = Mock()
        with patch.multiple(home, create=True, idle=idle, stop=stop, send=send, uno=Mock(),
                            finish=finish, busy=threading.Event(), stream=queue.Queue(),
                            last_end=(0, 0), follow_ticket=None, light=queue.Queue(),
                            device_state=home.device_state.copy(), client=None):
            timer = threading.Timer(2, stop.set)
            timer.start()
            try:
                home.wake_loop(None, detector, self.player)
            finally:
                timer.cancel()
            self.assertEqual(captured, [(8, (20+46)*320)])  # speech + silence threshold
            detector.return_value.AcceptWaveform.assert_not_called()
            self.assertEqual(self.board.write.call_count, 9)  # first packet and eight beep packets
            self.assertEqual(self.player.resume_after, 8)
            self.assertIsNone(home.follow_ticket)
            stop.clear()
            home.dispatch_voice(self.player, "turn off the kitchen light", 8, False)
            self.assertIn("KITCHEN_OFF", sent)
            home.speak.assert_called_once_with("Kitchen light off.", 8)
            self.assertEqual(self.board.write.call_args.args[0], b"PLAY\n"+b"\x10\0"*160)
            self.decode.assert_called_once()

    def test_music_command_or_alarm_cancels_auto_resume(self):
        self.music_wake()
        home.generation = self.player.resume_after = 8
        home.dispatch_voice(self.player, "pause the music", 8, False)
        self.assertEqual(self.player.offset, 320)
        home.generation = self.player.resume_after = 9
        home.speak.side_effect = lambda *args: home.alarm.set()
        home.dispatch_voice(self.player, "what time is it", 9, False)
        self.assertTrue(home.alarm.is_set())
        home.alarm.clear()
        home.generation = self.player.resume_after = 10
        home.dispatch_voice(self.player, "stop music", 10, False)
        self.assertFalse(self.player.tracks)
        self.board.write.assert_called_once()

    def test_confirmation_defers_resume(self):
        self.music_wake()
        home.generation = self.player.resume_after = 8
        with patch.object(home, "wake_enabled", True):
            home.dispatch_voice(self.player, "I want to save electricity", 8, False)
        self.assertEqual(home.pending[0], "SAVE")
        self.board.write.assert_called_once()
        home.generation = self.player.resume_after = 9
        home.dispatch_voice(self.player, "no", 9, False)
        self.assertEqual(self.board.write.call_count, 2)

    def test_navigation_and_voice_pause(self):
        for name in ("one.mp3", "two.mp3"):
            (self.root/name).touch()
        self.controls(["previous", "next", "pause"])
        self.say("play music")
        self.assertEqual([c.args[0].name for c in self.decode.call_args_list],
                         ["one.mp3", "two.mp3", "one.mp3"])
        self.assertEqual(self.player.offset, 320)
        home.speak.assert_called_once_with("Music paused.", 7)
        self.say("Badi, resume the music")
        self.assertEqual(self.board.write.call_count, 6)
        self.assertFalse(self.player.tracks)

    def test_single_track_skip_restarts(self):
        (self.root/"one.mp3").touch()
        self.controls(["next", "previous"])
        self.say("play music")
        self.assertEqual(self.decode.call_count, 3)
        self.assertEqual(self.board.write.call_count, 4)

    def test_house_mic_resume_queues_local_request(self):
        self.player.tracks = [self.root/"one.mp3"]
        stop, idle, voice = threading.Event(), queue.Queue(), queue.Queue()
        for _ in range(10):
            idle.put(bytes(320))
        detector = Mock()
        detector.return_value.Result.return_value = json.dumps(
            {"text": "body resume the music", "result": [{"conf": 1}]*4})
        enqueue = voice.put
        def finish(item):
            enqueue(item)
            stop.set()
        voice.put = finish
        home.chat.follow = None
        with patch.multiple(home, idle=idle, stop=stop, voice=voice, busy=threading.Event(),
                            finished=threading.Event(), last_end=(0, 0), follow_ticket=None):
            timer = threading.Timer(2, stop.set)
            timer.start()
            try:
                home.wake_loop(None, detector, self.player)
            finally:
                timer.cancel()
            self.assertEqual(voice.get_nowait(), (8, None, "resume music"))

    def test_local_volume_grammar(self):
        from badi_music import LEVELS
        self.assertEqual(set(LEVELS.values()), set(range(101)))
        for name, level in LEVELS.items():
            phrase = "badi set volume to " + name + " percent"
            result = {"text": phrase, "result": [{"conf": 1}]*len(phrase.split())}
            self.assertEqual(music_mic.recognize(result), level)

    def test_windows_input_cleanup(self):
        api = Mock()
        for name in ("waveInOpen", "waveInPrepareHeader", "waveInAddBuffer", "waveInStart"):
            getattr(api, name).return_value = 0
        cancel = threading.Event()
        api.waveInStart.side_effect = lambda handle: cancel.set() or 0
        with patch("music_mic.c.WinDLL", return_value=api, create=True):
            self.assertEqual(list(music_mic.frames(cancel)), [])
        api.waveInReset.assert_called_once()
        api.waveInClose.assert_called_once()
        self.assertEqual(api.waveInUnprepareHeader.call_count, api.waveInPrepareHeader.call_count)
