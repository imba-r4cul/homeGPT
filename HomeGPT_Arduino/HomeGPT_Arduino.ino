#include <Wire.h>
#include <hd44780.h>
#include <hd44780ioClass/hd44780_I2Cexp.h>
#include <DHT.h>

// HOMEGPT - ARDUINO UNO CONTROLLER

#define DHT_PIN 2
#define DHT_TYPE DHT11
#define FAN_PIN 4
#define FLAME_PIN A0

#define IR_THRESHOLD 100

DHT dht(DHT_PIN, DHT_TYPE);
hd44780_I2Cexp lcd;

// Sensor readings
float temperature = NAN;
float humidity = NAN;

int irPeak = 0;

// Device states
bool fanState = false;
bool warning = false;
bool listening = false;
unsigned long listenStart = 0;
bool lcdReady = false;

// Python sends two padded ASCII rows after a status report. If the PC stops
// refreshing them, restore the local sensor display without waiting for a stop.
char musicRows[32];
bool musicVisible = false;
unsigned long lastMusic = 0;

// Timing
unsigned long lastDHT = 0;
unsigned long lastDisplay = 0;
unsigned long lastSerial = 0;
unsigned long lastDetection = 0;

// Serial command buffer
char command[36];  // MP: + 32 cells + terminator
byte commandIndex = 0;
bool discardLine = false;

// ==========================================
// FAN CONTROL
// ==========================================

void setFan(bool state) {
  fanState = state;

  digitalWrite(FAN_PIN, state ? HIGH : LOW);

  if (state) {
    Serial.println(F("FAN:ON"));
  } else {
    Serial.println(F("FAN:OFF"));
  }
}

// ==========================================
// READ TEMPERATURE AND HUMIDITY
// ==========================================

void readDHT() {
  temperature = dht.readTemperature();
  humidity = dht.readHumidity();
}

// ==========================================
// KITCHEN INFRARED MONITORING
// ==========================================

void monitorKitchen() {
  int reading = analogRead(FLAME_PIN);

  if (reading > irPeak) {
    irPeak = reading;
  }

  if (reading >= IR_THRESHOLD) {
    lastDetection = millis();

    if (!warning) {
      warning = true;
      Serial.println(F("ALERT:ON"));
    }
  }

  if (warning &&
      millis() - lastDetection >= 3000) {

    warning = false;
    Serial.println(F("ALERT:OFF"));
  }
}

// ==========================================
// LCD DISPLAY
// ==========================================

void updateLCD() {
  if (!lcdReady) return;

  if (warning) {
    lcd.setCursor(0, 0);
    lcd.print(F("!! IR ALERT !!  "));

    lcd.setCursor(0, 1);
    lcd.print(F("Kitchen         "));

    return;
  }

  if (listening && millis() - listenStart < 12000UL) {
    lcd.setCursor(0, 0);
    lcd.print(F("BADI            "));
    lcd.setCursor(0, 1);
    lcd.print(F("Listening...    "));
    return;
  }
  listening = false;

  if (musicVisible && millis() - lastMusic < 3500UL) {
    for (byte row = 0; row < 2; ++row) {
      lcd.setCursor(0, row);
      for (byte col = 0; col < 16; ++col) {
        lcd.write((uint8_t)musicRows[row * 16 + col]);
      }
    }
    return;
  }
  musicVisible = false;
  lcd.setCursor(0, 0);

  if (isnan(temperature) || isnan(humidity)) {
    lcd.print(F("Sensor waiting  "));
  } else {
    lcd.print(F("T:"));
    byte digits = lcd.print(temperature, 1);
    lcd.print((char)223);
    lcd.print(F("C H:"));
    digits += lcd.print(humidity, 0);
    lcd.print('%');
    // Eight fixed cells plus the two numbers. Erase any previous song text.
    while (digits++ < 8) lcd.print(' ');
  }

  lcd.setCursor(0, 1);

  if (fanState) {
    lcd.print(F("BADI    Fan:ON  "));
  } else {
    lcd.print(F("BADI    Fan:OFF "));
  }
}

// ==========================================
// SEND DATA TO PYTHON
// ==========================================

void sendStatus() {
  Serial.print(F("TEMP:"));
  Serial.print(temperature, 1);

  Serial.print(F(",HUM:"));
  Serial.print(humidity, 0);

  Serial.print(F(",FAN:"));
  Serial.print(fanState ? 1 : 0);

  Serial.print(F(",IR:"));
  Serial.print(irPeak);

  Serial.print(F(",ALERT:"));
  Serial.print(warning ? 1 : 0);
  if (lcdReady) Serial.print(F(",LCD:1"));
  Serial.println();

  irPeak = 0;
}

// ==========================================
// PROCESS PYTHON COMMANDS
// ==========================================

void processCommand(const char* cmd) {
  if (strncmp(cmd, "MP:", 3) == 0) {
    if (strcmp(cmd + 3, "OFF") == 0) {
      musicVisible = false;
    } else if (strlen(cmd + 3) == sizeof(musicRows)) {
      memcpy(musicRows, cmd + 3, sizeof(musicRows));
      lastMusic = millis();
      musicVisible = true;
    }
    return;
  }

  if (!strcmp(cmd, "LISTEN_ON") || !strcmp(cmd, "LISTEN_OFF")) {
    listening = !strcmp(cmd, "LISTEN_ON");
    listenStart = millis();
    updateLCD();
    Serial.println(listening ? F("LCD:LISTEN") : F("LCD:IDLE"));
    return;
  }

  if (strcmp(cmd, "FAN_ON") == 0) {
    setFan(true);
    updateLCD();
  }

  else if (strcmp(cmd, "FAN_OFF") == 0) {
    setFan(false);
    updateLCD();
  }

  else if (strcmp(cmd, "STATUS") == 0) {
    sendStatus();
  }

  else if (strcmp(cmd, "PING") == 0) {
    Serial.println(F("PONG"));
  }
}

// ==========================================
// RECEIVE SERIAL COMMANDS
// ==========================================

void receiveCommands() {

  while (Serial.available()) {

    char incoming = Serial.read();

    if (incoming == '\n') {
      command[commandIndex] = '\0';

      if (!discardLine && commandIndex > 0) {
        processCommand(command);
      }

      commandIndex = 0;
      discardLine = false;
    }

    else if (incoming != '\r') {
      if (incoming < 32 || incoming > 126 || commandIndex >= sizeof(command) - 1) {
        discardLine = true;
      } else {
        command[commandIndex++] = incoming;
      }
    }
  }
}

// ==========================================
// SYSTEM INITIALIZATION
// ==========================================

void setup() {

  Serial.begin(9600);

  // Fan starts OFF
  digitalWrite(FAN_PIN, LOW);
  pinMode(FAN_PIN, OUTPUT);

  pinMode(FLAME_PIN, INPUT);

  dht.begin();

  if (lcd.begin(16, 2) == 0) {

    lcdReady = true;
    lcd.backlight();
    lcd.clear();

    lcd.setCursor(0, 0);
    lcd.print(F("      BADI"));

    lcd.setCursor(0, 1);
    lcd.print(F("System Starting"));

  } else {
    Serial.println(F("ERROR:LCD"));
  }

  delay(2000);

  readDHT();
  lastDHT = millis();

  if (lcdReady) {
    lcd.clear();
  }

  updateLCD();

  Serial.println(F("HOMEGPT_UNO_READY"));
}

// ==========================================
// MAIN PROGRAM
// ==========================================

void loop() {

  unsigned long now = millis();

  // Continuously monitor the kitchen
  monitorKitchen();

  // Listen for Python commands
  receiveCommands();

  // Update temperature every 2 seconds
  if (now - lastDHT >= 2000) {
    lastDHT = now;
    readDHT();
  }

  // Refresh LCD every 250 milliseconds
  if (now - lastDisplay >= 250) {
    lastDisplay = now;
    updateLCD();
  }

  // Send sensor data every 500 milliseconds
  if (now - lastSerial >= 500) {
    lastSerial = now;
    sendStatus();
  }
}
