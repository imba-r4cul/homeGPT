# HomeGPT V4 experimental house microphone

This folder contains a separate ESP32-S3 sketch. Creating it does not change
the installed V3 firmware. No upload is part of the build or launcher.

## Which launcher to use

- With V3 installed, use START_HOMEGPT.cmd --dual-mic for dual-mic music.
- With V4 installed, START_HOMEGPT.cmd selects the house
  microphone for idle wake detection, music shortcuts, requests after the
  beep, follow-ups and push-to-talk. The laptop still runs Python and Vosk.
  It never opens the Windows microphone in V4 mode.
- START_HOMEGPT.cmd --offline keeps recognition local. Otherwise activated
  commands may use OpenAI under the usual HomeGPT settings.
- Run one controller at a time. Using START_HOMEGPT.cmd --dual-mic with V4
  selects the original dual-mic protocol. Switching modes leaves firmware unchanged.

## Compile-only reference

Tested with the installed ESP32 core 3.3.12 and the XIAO ESP32S3 board
profile. Hardware CDC and JTAG and USB CDC On Boot are required.
Run from the project root if arduino-cli is available on PATH.

    arduino-cli compile --fqbn esp32:esp32:XIAO_ESP32S3:USBMode=hwcdc,CDCOnBoot=default HomeGPT_ESP32_V4

## What changes during music

The controller checks for HOMEGPT_V4_READY before starting audio. V4 uses
separate I2S receive and transmit buffers. MUSIC carries a 320-byte speaker
packet and MUSIC:320 returns a house microphone packet. The normal PLAY
command for replies and beeps suppresses wake audio. The speaker and mic
still share clocks. The ESP32 pin assignments and Uno protocol are unchanged.

Python uses a short history of speaker audio to reduce delayed copies of the
music. This simple filter cannot remove all room reflections, clipping or
speaker distortion. A real room may produce missed or false wake detections.

Once a hardware test is approved, first check for both the V4 handshake and
the normal microphone-ready message. During music, wait for the house mic
receiving audio message. Say "Badi" alone, wait for the beep, then ask a
question. Use a single phrase for shortcuts like "Badi, pause the music".
Use the talk button if recognition is unreliable. A missing microphone stream
does not cause a switch to the laptop mic.
