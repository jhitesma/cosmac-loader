// cosmac-loader bridge: USB serial in, two EF lines out.
//
// Default wiring (5 V boards: Uno, Nano, Pro Mini 5 V, Leonardo):
//   CLK_PIN  D2 -> 1k -> the host's clock /EF line (see `cosmac-load keyin`)
//   DAT_PIN  D3 -> 1k -> the host's data  /EF line
//            The 1k limits the current if something else on the host (a
//            keypad, another card) drives the same line at the same time.
//            Which /EF lines is up to you: the bootstrap is built for them.
//   Q_PIN    D4 <- 1802 Q (optional: lets the tool read the result)
//   GO_PIN   D5 -> push button to GND (only used with a payload.h)
//   GND      -> the host's ground
// 3.3 V boards (ESP32, RP2040, ...) need a 74HCT buffer powered from 5 V:
// a 3.3 V high is not a reliable high for the 1802's 5 V CMOS inputs.
// Set INVERT to 1 if your buffer inverts.
//
// Serial protocol (115200 baud) is in cosmac_loader/link.py and docs/PROTOCOL.md.
// With a payload.h beside this file (`cosmac-load sketch`), the board also
// loads on its own: press the GO button or send 'G'.

#include "wire.h"

#if defined(__AVR__)
#include <avr/pgmspace.h>
#endif
#ifndef PROGMEM
#define PROGMEM
#endif
#ifndef pgm_read_byte
#define pgm_read_byte(p) (*(const uint8_t *)(p))
#endif

#if defined(__has_include)
#if __has_include("payload.h")
#include "payload.h"
#endif
#endif

#ifndef CLK_PIN
#define CLK_PIN 2
#endif
#ifndef DAT_PIN
#define DAT_PIN 3
#endif
#ifndef Q_PIN
#define Q_PIN 4
#endif
#ifndef GO_PIN
#define GO_PIN 5
#endif
#ifndef INVERT
#define INVERT 0
#endif

static const uint8_t PROTOCOL = 1;
static WireTiming timing = {200, 600};

// The /EF inputs are active low, so asserted drives the pin low.
void wire_clk(bool asserted) { digitalWrite(CLK_PIN, (asserted != INVERT) ? LOW : HIGH); }
void wire_dat(bool asserted) { digitalWrite(DAT_PIN, (asserted != INVERT) ? LOW : HIGH); }
void wire_wait_us(uint32_t us) {
  // AVR's delayMicroseconds is only accurate below 16383, so long waits go in steps.
  while (us > 10000) { delayMicroseconds(10000); us -= 10000; }
  if (us) delayMicroseconds(us);
}

// Gives up after 2 s so a PC that dies mid-command can't wedge the bridge.
static int readByteBlocking() {
  unsigned long t0 = millis();
  while (!Serial.available()) {
    if (millis() - t0 > 2000) return -1;
  }
  return Serial.read();
}

static uint16_t readU16() {
  int lo = readByteBlocking(), hi = readByteBlocking();
  return (uint16_t)((lo & 0xFF) | ((hi & 0xFF) << 8));
}

#ifdef PAYLOAD
static void sendPayload() {
  WireTiming t = {PAYLOAD_PHASE_US, PAYLOAD_GAP_US};
  digitalWrite(LED_BUILTIN, HIGH);
  for (uint16_t i = 0; i < sizeof(PAYLOAD_DATA); i++) {
    if (i == PAYLOAD_STAGE2_LEN && PAYLOAD_STAGE2_LEN) wire_wait_us((uint32_t)PAYLOAD_SETTLE_MS * 1000);
    wire_send_byte(pgm_read_byte(&PAYLOAD_DATA[i]), t);
  }
  digitalWrite(LED_BUILTIN, LOW);
  Serial.println(F("payload sent"));
}
#endif

void setup() {
  // Latch the idle (high) level before the pins become outputs: an output
  // that starts low for even a moment is a clock pulse to a waiting bootstrap.
  wire_idle();
  pinMode(CLK_PIN, OUTPUT);
  pinMode(DAT_PIN, OUTPUT);
  wire_idle();
  pinMode(Q_PIN, INPUT_PULLUP);   // unwired reads 1; the 1802 drives it otherwise
  pinMode(GO_PIN, INPUT_PULLUP);
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);
}

void loop() {
#ifdef PAYLOAD
  if (digitalRead(GO_PIN) == LOW) {
    delay(30);
    if (digitalRead(GO_PIN) == LOW) {
      sendPayload();
      while (digitalRead(GO_PIN) == LOW) {}
    }
  }
#endif
  if (!Serial.available()) return;
  int c = Serial.read();
  switch (c) {
    case 'I':
      Serial.print(F("cosmac-loader "));
      Serial.println(PROTOCOL);
      break;
    case 'T':
      timing.phase_us = readU16();
      timing.gap_us = readU16();
      Serial.write('K');
      break;
    case 'D': {
      int n = readByteBlocking();
      uint8_t buf[64];
      if (n < 1 || n > 64) { Serial.write('E'); break; }
      for (int i = 0; i < n; i++) {
        int b = readByteBlocking();
        if (b < 0) { Serial.write('E'); return; }
        buf[i] = (uint8_t)b;
      }
      // Read the whole chunk before sending any of it: if the PC stalls
      // mid-chunk we answer E with nothing on the wire, instead of leaving
      // stage 2 holding half a record.
      digitalWrite(LED_BUILTIN, HIGH);
      for (int i = 0; i < n; i++) wire_send_byte(buf[i], timing);
      digitalWrite(LED_BUILTIN, LOW);
      Serial.write('K');
      break;
    }
    case 'W':
      wire_wait_us((uint32_t)readU16() * 1000);
      Serial.write('K');
      break;
    case 'Q':
      Serial.write(digitalRead(Q_PIN) ? '1' : '0');
      break;
#ifdef PAYLOAD
    case 'G':
      sendPayload();
      break;
#endif
    default:
      break;
  }
}
