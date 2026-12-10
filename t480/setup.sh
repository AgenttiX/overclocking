#!/usr/bin/env bash
set -euo pipefail

if [ "${EUID}" -ne 0 ]; then
    echo "This script must be run as root." >&2
    exit 1
fi

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"

cp "${SCRIPT_DIR}/thinkfan.conf" /etc/modprobe.d/thinkfan.conf
cp "${SCRIPT_DIR}/throttled.conf" /etc/throttled.conf

modprobe -r thinkpad_acpi
modprobe thinkpad_acpi

echo "Configuration ready"
