#!/usr/bin/env bash
# Run in the CNB Ubuntu 24.04 container only.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
    ca-certificates binutils desktop-file-utils dpkg-dev \
    python3-venv libpython3.12t64 python3-gi \
    gir1.2-gtk-3.0 gir1.2-webkit2-4.1 gir1.2-secret-1
dpkg --print-architecture
python3 --version
