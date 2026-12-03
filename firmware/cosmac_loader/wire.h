// cosmac-loader wire protocol: the bit timing, shared by the sketch and the
// host-side test (tests/fw_wire_test.cpp), which checks it against the
// Python waveform the simulator uses.
//
// The board-specific parts are three functions the includer defines:
//   void wire_clk(bool asserted);   // asserted = /EF line low
//   void wire_dat(bool asserted);   // asserted = /EF line low = a 1 bit
//   void wire_wait_us(uint32_t us);
#pragma once
#include <stdint.h>

void wire_clk(bool asserted);
void wire_dat(bool asserted);
void wire_wait_us(uint32_t us);

struct WireTiming {
  uint16_t phase_us;   // each half of a bit
  uint16_t gap_us;     // extra pause after each byte
};

inline void wire_idle() {
  wire_clk(false);
  wire_dat(false);
}

// MSB first: set data, wait, assert clock, wait, release clock; gap after the byte.
inline void wire_send_byte(uint8_t b, const WireTiming &t) {
  for (int8_t i = 7; i >= 0; i--) {
    wire_dat((b >> i) & 1);
    wire_wait_us(t.phase_us);
    wire_clk(true);
    wire_wait_us(t.phase_us);
    wire_clk(false);
  }
  wire_wait_us(t.gap_us);
}
