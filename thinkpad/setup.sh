#!/usr/bin/env bash
set -euo pipefail

if [ "${EUID}" -ne 0 ]; then
    echo "This script must be run as root." >&2
    exit 1
fi

if [ $# -ne 1 ]; then
  echo "Please give the configuration directory name as the argument." >&2
  exit 1
fi

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
REPO_DIR="$(dirname "${SCRIPT_DIR}")"
CONF_DIR="${REPO_DIR}/${1}"

cp "${SCRIPT_DIR}/thinkfan.conf" /etc/modprobe.d/thinkfan.conf
cp "${CONF_DIR}/thinkfan.yaml" /etc/modprobe.d/thinkfan.yaml
if [ -f "${CONF_DIR}/throttled.conf" ]; then
  cp "${CONF_DIR}/throttled.conf" /etc/throttled.conf
fi

modprobe -r thinkpad_acpi
modprobe thinkpad_acpi
update-initramfs -u

echo "Configuration ready"
