#!/usr/bin/env bash
# Install KiCad 10 on Ubuntu 24.04 (CI runner or a clean machine) together with the Python packages the generators
# need under the system interpreter, which is the interpreter that carries pcbnew on Linux.
#   sudo is used when not root.  Nothing else on the machine is changed.
set -euo pipefail
SUDO=""; [ "$(id -u)" -eq 0 ] || SUDO="sudo"
export DEBIAN_FRONTEND=noninteractive
$SUDO add-apt-repository -y ppa:kicad/kicad-10.0-releases
$SUDO apt-get -o Acquire::Retries=5 update -qq
$SUDO apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
    kicad kicad-symbols kicad-footprints \
    libngspice0 \
    python3-numpy python3-yaml python3-shapely python3-scipy python3-pytest
kicad-cli version
