# Dev container for cosmac-loader: Python tool + simulator tests, a host C++
# compiler for the firmware timing test, Node for the key-in page's tests,
# and arduino-cli for the real build.
FROM mcr.microsoft.com/devcontainers/base:ubuntu-24.04

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 python3-pip python3-venv python3-pytest python3-serial \
      make g++ nodejs curl ca-certificates git \
 && rm -rf /var/lib/apt/lists/*

# arduino-cli (the AVR core is installed per user in post-create.sh)
ARG ARDUINO_CLI_VERSION=1.2.2
RUN curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh \
      | BINDIR=/usr/local/bin sh -s "${ARDUINO_CLI_VERSION}"
