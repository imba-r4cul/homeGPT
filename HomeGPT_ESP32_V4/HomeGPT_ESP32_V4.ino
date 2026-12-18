// Experimental HomeGPT V4, XIAO ESP32-S3. GPIO numbers match V3.
// Native USB: Hardware CDC and JTAG, USB CDC On Boot enabled.
#include <ESP_I2S.h>
#include <driver/i2s_std.h>

#if !ARDUINO_USB_MODE || !ARDUINO_USB_CDC_ON_BOOT
#error Select Hardware CDC and JTAG and enable USB CDC On Boot.
#endif

constexpr int pins[] = {4, 6, 2, 1};
const char *rooms[] = {"LIVING", "KITCHEN", "BEDROOM", "MASTER"};
constexpr int button = 9;
constexpr int samples = 160;  // 10 ms at 16 kHz
struct Block {
  int16_t pcm[samples];
};
static_assert(sizeof(Block) == 320, "USB audio frame size");

I2SClass audio;
QueueHandle_t micQueue;
bool ready = false, rec = false, down = false, raw = false;
bool warning = false, streamMic = false, music = false;
uint32_t changed = 0, started = 0, alertAt = 0, toneAt = 0, lastPlay = 0, renew = 0;
String line;

// Dedicated RX DMA reader. Only loop() owns Serial and speaker TX.
void capture(void *) {
  int32_t input[samples][2];
  Block block;
  for (;;) {
    size_t n = 0;
    esp_err_t result = i2s_channel_read(audio.rxChan(), input, sizeof(input), &n, 100);
    if (result != ESP_OK || n != sizeof(input)) {
      delay(2);
      continue;
    }
    for (int i = 0; i < samples; ++i) {
      int32_t x = (input[i][0] >> 16) * 8;
      block.pcm[i] = constrain(x, -32768, 32767);
    }
    if (xQueueSend(micQueue, &block, 0) != pdTRUE) {
      // Bound latency if USB stalls. Never block the I2S reader on the PC.
      Block discarded;
      xQueueReceive(micQueue, &discarded, 0);
      xQueueSend(micQueue, &block, 0);
    }
  }
}

bool outputBlock(const Block &block) {
  static int32_t output[samples][2];
  for (int i = 0; i < samples; ++i)
    output[i][0] = output[i][1] = int32_t(block.pcm[i]) * 65536;
  size_t n = 0;
  return i2s_channel_write(audio.txChan(), output, sizeof(output), &n, 100) == ESP_OK
         && n == sizeof(output);
}

void finishRec(bool cancel) {
  if (rec) Serial.println(cancel ? "REC_CANCEL" : "REC_END");
  rec = false;
}

void command(const String &s) {
  // MUSIC is the only playback type that permits simultaneous wake audio.
  // PLAY retains V3 suppression for replies, wake beeps and legacy controllers.
  if (s == "PLAY" || s == "MUSIC") {
    Block block;
    size_t n = 0;
    uint32_t t = millis();
    while (n < sizeof(block) && millis() - t < 500) {
      int c = Serial.read();
      if (c >= 0) reinterpret_cast<uint8_t *>(&block)[n++] = c;
      else delay(1);
    }
    if (n != sizeof(block) || !ready) Serial.println("PLAY_ERROR");
    else if (warning || rec) Serial.println("PLAY_BUSY");
    else if (!outputBlock(block)) Serial.println("PLAY_ERROR");
    else {
      lastPlay = millis();
      music = s == "MUSIC";
      Serial.println("PLAY_OK");
    }
    return;
  }
  if (s == "V4?") { Serial.println(ready ? "HOMEGPT_V4_READY" : "ERROR:AUDIO"); return; }
  if (s == "PING") { Serial.println("PONG"); return; }
  if (s == "WAKE_ON") {
    streamMic = ready;
    renew = millis();
    Serial.println(ready ? "WAKE_READY" : "ERROR:AUDIO");
    return;
  }
  if (s == "WAKE_OFF") { streamMic = false; music = false; return; }
  if (s == "ALERT_ON") {
    if (!warning) toneAt = millis();
    warning = true;
    music = false;
    alertAt = millis();
    finishRec(true);
    return;
  }
  if (s == "ALERT_OFF") { warning = false; return; }
  bool on = s.endsWith("_ON");
  if (!on && !s.endsWith("_OFF")) return;
  String room = s.substring(0, s.lastIndexOf('_'));
  bool found = false;
  for (int i = 0; i < 4; ++i) {
    if (room == "ALL" || room == rooms[i]) {
      digitalWrite(pins[i], on ? HIGH : LOW);
      found = true;
    }
  }
  if (found) { Serial.print("OK:"); Serial.println(s); }
}

void setup() {
  for (int p : pins) { pinMode(p, OUTPUT); digitalWrite(p, LOW); }
  pinMode(button, INPUT_PULLUP);
  Serial.setRxBufferSize(4096);
  Serial.setTxBufferSize(4096);
  Serial.begin(115200);
  line.reserve(40);
  audio.setPins(3, 7, 5, 8);  // BCLK, WS, amplifier DIN, microphone SD
  micQueue = xQueueCreate(6, sizeof(Block));
  ready = micQueue && audio.begin(I2S_MODE_STD, 16000, I2S_DATA_BIT_WIDTH_32BIT,
                                 I2S_SLOT_MODE_STEREO)
          && audio.rxChan() && audio.txChan()
          && xTaskCreate(capture, "mic", 6144, nullptr, 3, nullptr) == pdPASS;
}

void loop() {
  while (Serial.available()) {
    int c = Serial.read();
    if (c == '\n') { command(line); line = ""; break; }
    if (c >= 32 && c <= 126 && line.length() < 40) line += char(c);
  }
  uint32_t now = millis();
  if (now - renew > 12000 || !Serial) streamMic = false;
  if (now - alertAt > 3500) warning = false;
  if (now - lastPlay >= 100) music = false;
  bool b = digitalRead(button) == LOW;
  if (raw != b) { raw = b; changed = now; }
  if (raw != down && now - changed >= 30) {
    down = raw;
    if (down && ready && !warning && Serial) {
      xQueueReset(micQueue);
      started = now;
      rec = true;
      Serial.println("REC_START");
    } else finishRec(false);
  }
  if (rec && now - started >= 6000) finishRec(false);
  if (!ready) { delay(2); return; }
  Block block;
  if (warning) {
    bool sound = ((now - toneAt) / 300) % 2 == 0;
    for (int i = 0; i < samples; ++i)
      block.pcm[i] = sound ? ((i % 16 < 8) ? 9000 : -9000) : 0;
    outputBlock(block);
    lastPlay = millis();
    xQueueReset(micQueue);
    return;
  }
  if (xQueueReceive(micQueue, &block, 0) != pdTRUE) {
    if (!Serial.available()) delay(1);
    return;
  }
  if (!Serial || (!rec && (!streamMic || (!music && now - lastPlay < 100)))) return;
  if (!rec && Serial.availableForWrite() < 384) return;
  Serial.println(rec ? "AUDIO:320" : music ? "MUSIC:320" : "IDLE:320");
  Serial.write(reinterpret_cast<uint8_t *>(&block), sizeof(block));
}
