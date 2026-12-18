#include <DHT.h>

const int DHT_PIN = 2;     // Living room DHT11 data
const int FLAME_PIN = A0;  // Kitchen infrared sensor
const int FAN_PIN = 4;     // Keep fan off during this test
const int IR_THRESHOLD = 100;  // Based on your remote test

DHT dht(DHT_PIN, DHT11);
unsigned long lastReport = 0;
int peakIR = 0;

void setup() {
  Serial.begin(9600);
  pinMode(FAN_PIN, OUTPUT);
  digitalWrite(FAN_PIN, LOW);
  dht.begin();
}

void loop() {
  // Keep the highest reading so a short remote pulse shows up.
  int reading = analogRead(FLAME_PIN);
  if (reading > peakIR) peakIR = reading;

  if (millis() - lastReport < 2000) return;
  lastReport = millis();

  float humidity = dht.readHumidity();
  float temperature = dht.readTemperature();

  if (isnan(humidity) || isnan(temperature)) {
    Serial.print("Living room: DHT11 read failed");
  } else {
    Serial.print("Living room: ");
    Serial.print(temperature, 1);
    Serial.print(" C, ");
    Serial.print(humidity, 0);
    Serial.print("% humidity");
  }

  Serial.print(" | Kitchen IR peak: ");
  Serial.print(peakIR);
  Serial.println(peakIR >= IR_THRESHOLD ? " (IR detected)" : " (Normal)");
  peakIR = 0;
}