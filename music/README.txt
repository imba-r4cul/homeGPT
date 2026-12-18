Put local MP3 songs here or in subfolders. Maximum 15 minutes per file.
To start with a specific track, say "Badi, play Teach Me How to Dougie" in one
phrase at idle or during music. You can also say "Badi", wait for the beep
and say "Play Iris". Use "play the song Calm" to distinguish a title from
a category. A title request starts the full library at that song. Next and
previous cross folder boundaries in path order. Uninterrupted playback wraps
to the first file and stops before repeating the requested song. Volume stays
the same. Category requests still limit playback to the chosen folder.

Titles come from MP3 filenames across all music folders. Exact matches win.
For nicknames and artist names, edit music_aliases.json in the HomeGPT root.
Use the MP3 filename including .mp3 as the key, and a list of spoken names
without "play" as the value. For example, say "Badi, play Goo Goo Dolls"
or wait for the beep and say "Play something by Phil Collins".
Restart after editing. Aliases are matched locally before fuzzy matching
and GPT interpretation. The dictionary is never sent to GPT. If a name
matches multiple files, use a more specific name. New MP3s work by
filename even without a dictionary entry.
Small transcription differences like "Doggy" for "Dougie" can match. If
several titles are equally close, use the full title. Give duplicate files
distinct names to distinguish them. Unmatched requests keep the old playlist.
Restart HomeGPT after adding or renaming songs to refresh the one-phrase
Vosk vocabulary. For names the offline English model cannot recognize, try
the two-step request after the beep with online transcription enabled.

Double-click START_HOMEGPT.cmd for the ESP32 house microphone throughout playback.
Run START_HOMEGPT.cmd --dual-mic to use the laptop mic during music.
Run one controller at a time. Append --offline to keep speech recognition local.

For a request in your own words, say "Badi", wait for the beep, then ask
"Play something that makes me dance" or "You decide what to play".
Known commands and matching titles use local rules first. When online, Badi
can send an unfamiliar music request as text to the configured command model.
Normal online speech transcription still applies. The music interpreter
does not upload MP3s or a list of filenames. It can pick dance, calming,
opm, acoustic, shuffle, a title you named, or a playback control.
Playback uses only local files. One-phrase shortcuts still use local Vosk.

Each category is a folder directly under music. Add MP3s to dance, disco, opm,
calming, romantic, party, study or acoustic. A category includes its nested
folders. Empty categories report that there are no songs available.

Try these as one phrase, including while music is playing:
  Badi, play disco music
  Badi, play an O P M song
  Badi, play a calming song
  Badi, shuffle disco music

Conversational shortcuts work from idle and while music is playing.
Say the full phrase together, or say "Badi", wait for the beep, then ask.

  dance      I want to dance / Let's dance / Let's party / Play something upbeat
  calming    I want to relax / I'm stressed / Play something peaceful
  opm        Play Filipino music / Play a local song
  acoustic   Play some guitar music / Play something acoustic

Dance and disco requests prefer their own folder. If one is missing or
has no MP3s, Badi uses the other folder.
These are local phrase matches. For example, "I don't want to dance" does
not request a playlist. To change the mappings, see MUSIC_REQUESTS in badi_music.py.

Alternatively, say "Badi", wait for the beep, then say "play disco music".
This two-step form also supports additional folders with simple names:
create music/jazz and say "play jazz music". New files are scanned when you
request a playlist. Next and previous stay in the selected category.
Plain "play music" includes every folder plus MP3s directly under music.
To shuffle that whole library, say "Badi" followed by any of these requests
in one phrase or after the beep. Playback continues through the shuffled list.
  Play any music
  Play any song
  Play something
  Play a random song
  Surprise me with some music
  Play whatever you want

Say "Badi", wait for the beep, then say "play music" or "shuffle my playlist".
The playlist plays once in filename/path order unless shuffled.
During playback, wait for "V4 house mic receiving audio" or "Music mic ready".
Say "Badi" alone, wait for the music to pause
and the house speaker to beep, then speak one normal request into the house
microphone, e.g. "Turn off the kitchen light". The track resumes at its
previous position and volume after the answer or if you say nothing.
If Badi asks for confirmation, answer at the next beep. For another
question after playback resumes, say "Badi" again. A false wake can open
the same short recording window as a normal wake. Use --offline if needed.

For these music shortcuts, say the entire phrase without waiting for a beep.

  Badi, pause the music    Keep the current position and return to house mic
  Badi, resume the music   Say this to the house mic after "Music paused"
  Badi, stop the music     Clear the playlist and position
  Badi, next song          Advance, wrapping to the first song
  Badi, previous song      Go back, wrapping to the last song
  Badi, lower the volume   Reduce music by 20 percentage points
  Badi, increase the volume   Raise music by 20 percentage points
  Badi, set volume to fifty percent   Choose a whole percentage from 0 to 100

Skipping with one MP3 restarts it. Music starts at 50% each launch and
retains its level between tracks. Zero mutes music while playback continues.
The console shows volume changes. Speech and wake beep levels stay unchanged.
The music listener uses local Vosk and does not save or upload recordings.
Noise can cause missed or false commands. Use START_HOMEGPT.cmd --dual-mic
with --no-music-mic or --button-only to disable these shortcuts.
Hold the talk button
as a fallback. When paused, you can also say "Badi", wait for the normal
beep, and then say "resume music".
Any button interruption pauses playback, even when you ask about the house.
Button interruptions, kitchen alerts and explicit pauses require a manual
resume. After an alert has cleared, say "Badi, resume the music" to continue.

The experimental player uses Windows PowerShell and Windows media codecs
to prepare one temporary WAV at a time. No MP3 is sent to a cloud service.
Normal voice transcription settings still apply. Run py -3.10 racul.py
without flags to disable music. Ctrl+C performs normal HomeGPT shutdown,
which requests lights and fan off.
