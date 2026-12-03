// Just enough of the Arduino API to compile the sketch on the host
// (tests/test_firmware.py). The real build is arduino-cli (make fw, CI).
#pragma once
#include <stdint.h>
#include <stddef.h>
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define LED_BUILTIN 13
#define F(s) (s)
inline void pinMode(int, int) {}
inline void digitalWrite(int, int) {}
inline int digitalRead(int) { return 1; }
inline void delay(unsigned long) {}
inline void delayMicroseconds(unsigned int) {}
inline unsigned long millis() { return 0; }
struct SerialStub {
  void begin(long) {}
  int available() { return 0; }
  int read() { return -1; }
  size_t write(uint8_t) { return 1; }
  size_t print(const char *) { return 0; }
  size_t print(int) { return 0; }
  size_t println(const char *) { return 0; }
  size_t println(int) { return 0; }
};
static SerialStub Serial;
