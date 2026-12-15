#!/usr/bin/env bash
# Install KiCad 10 on Ubuntu 24.04 (CI runner or a clean machine) together with the Python packages the generators
# need under the system interpreter, which is the interpreter that carries pcbnew on Linux.
#   sudo is used when not root.  Nothing else on the machine is changed.
set -euo pipefail
SUDO=""; [ "$(id -u)" -eq 0 ] || SUDO="sudo"
export DEBIAN_FRONTEND=noninteractive
# Launchpad occasionally answers the PPA key lookup with HTTP 500 ("GPGKeyTemporarilyNotFoundError"); retry it.
for attempt in 1 2 3 4; do
    if $SUDO add-apt-repository -y ppa:kicad/kicad-10.0-releases; then
        break
    fi
    [ "$attempt" -lt 4 ] || { echo "adding the KiCad PPA failed after $attempt attempts" >&2; exit 1; }
    echo "adding the KiCad PPA failed (attempt $attempt); retrying in 30 s" >&2
    sleep 30
done
# The Ubuntu mirrors occasionally refuse single package downloads ("Connection failed"); retry the whole step.
PACKAGES="kicad kicad-symbols kicad-footprints libngspice0 python3-numpy python3-yaml python3-shapely python3-scipy python3-pytest"
for attempt in 1 2 3 4; do
    # The index refresh also contacts every other repository configured on the machine; one of those being down
    # (seen: a vendor repository answering 403 on a CI runner) must not stop this script. What decides is the install:
    # it fails if the KiCad or Ubuntu indexes were not refreshed.
    $SUDO apt-get -o Acquire::Retries=5 update -qq \
        || echo "apt-get update reported errors (possibly a repository unrelated to KiCad); the install decides" >&2
    if $SUDO apt-get -o Acquire::Retries=5 install -y --no-install-recommends $PACKAGES; then
        break
    fi
    [ "$attempt" -lt 4 ] || { echo "KiCad installation failed after $attempt attempts" >&2; exit 1; }
    echo "package download failed (attempt $attempt); retrying in 30 s" >&2
    sleep 30
done
kicad-cli version
