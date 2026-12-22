#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -f .agents/skills/handoffdeck/scripts/launch.py ]; then
  exec python3 -I -B .agents/skills/handoffdeck/scripts/launch.py --hub --open --lang zh
fi
exec python3 -I -B ../scripts/launch.py --hub --open --lang zh
