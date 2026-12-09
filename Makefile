# cosmac-loader: test, examples, firmware
PY ?= python3
LOAD := $(PY) bin/cosmac-load
FQBN ?= arduino:avr:nano
PORT ?=

.PHONY: all test examples fw fw-hex upload demo site tools clean
all: test fw

# Simulator, loader, image and firmware-timing tests (no hardware needed)
test: examples
	$(PY) -m pytest -q

examples: examples/qblink.hex
examples/%.hex: examples/%.asm cosmac_loader/asm1802.py
	$(LOAD) asm $< $@

# Build the bridge firmware (arduino-cli; in the dev container).
# FQBN=arduino:avr:uno, arduino:avr:nano:cpu=atmega328old for old-bootloader Nanos, ...
fw:
	arduino-cli compile --fqbn $(FQBN) --warnings all firmware/cosmac_loader

upload: fw
	@test -n "$(PORT)" || (echo "usage: make upload PORT=/dev/ttyUSB0" && false)
	arduino-cli upload --fqbn $(FQBN) -p $(PORT) firmware/cosmac_loader

# A whole load in the simulator for every host
demo: examples
	for h in pe-elf avi-elf-ii membership-card; do \
	  $(LOAD) sim --host $$h examples/qblink.hex --run 0 || exit 1; done

# The page (GitHub Pages) into build/site; serve it with
#   python3 -m http.server -d build/site   (Web Serial needs http://localhost or https)
# With arduino-cli it embeds the bridge firmware so the page can flash an Uno or Nano.
FW_HEX := build/fw/cosmac_loader.ino.hex
site:
	@if command -v arduino-cli >/dev/null; then $(MAKE) --no-print-directory fw-hex; \
	  else echo "no arduino-cli: building the page without firmware to flash"; fi
	$(PY) -m cosmac_loader.site build/site $$(test -f $(FW_HEX) && echo $(FW_HEX))

# The bridge the page flashes: one image serves the ATmega328P (Uno, Nano),
# and a payload.h would turn it into a one-program loader
fw-hex:
	@test ! -f firmware/cosmac_loader/payload.h || \
	  (echo "firmware/cosmac_loader/payload.h exists (from cosmac-load sketch): move it away first" && false)
	arduino-cli compile --fqbn arduino:avr:uno --output-dir build/fw firmware/cosmac_loader

tools:
	@echo "python3:     $$($(PY) --version 2>&1)"
	@echo "pytest:      $$($(PY) -m pytest --version 2>&1 | head -n1)"
	@echo "pyserial:    $$($(PY) -c 'import serial; print(serial.__version__)' 2>/dev/null || echo 'not installed')"
	@echo "node:        $$(node --version 2>/dev/null || echo 'not installed')"
	@echo "g++:         $$(g++ --version 2>/dev/null | head -n1 || echo 'not installed')"
	@echo "arduino-cli: $$(arduino-cli version 2>/dev/null || echo 'not installed')"
	@echo "avr core:    $$(arduino-cli core list 2>/dev/null | grep arduino:avr || echo 'not installed')"
	@echo "claude:      $$(claude --version 2>/dev/null || echo 'not installed')"

clean:
	rm -rf build .pytest_cache firmware/cosmac_loader/payload.h
