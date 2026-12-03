// Host build of the firmware's wire routine (firmware/cosmac_loader/wire.h).
// Prints every line change as "t clk dat"; tests/test_firmware.py compares
// it with cosmac_loader.core.waveform.
// usage: fw_wire_test PHASE_US GAP_US BYTE...
#include <cstdio>
#include <cstdlib>
#include "../firmware/cosmac_loader/wire.h"

static unsigned long now = 0;
static bool clk = false, dat = false;
static void emit() { std::printf("%lu %d %d\n", now, clk ? 1 : 0, dat ? 1 : 0); }
void wire_clk(bool a) { clk = a; emit(); }
void wire_dat(bool a) { dat = a; emit(); }
void wire_wait_us(uint32_t us) { now += us; }

int main(int argc, char **argv) {
  if (argc < 3) return 2;
  WireTiming t = {(uint16_t)std::atoi(argv[1]), (uint16_t)std::atoi(argv[2])};
  for (int i = 3; i < argc; i++) wire_send_byte((uint8_t)std::strtol(argv[i], nullptr, 16), t);
  return 0;
}
