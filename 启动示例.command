#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -d demo/.handoffdeck ] && [ ! -d demo/.relayboard ]; then
  python3 -B board.py --project demo init --demo
fi
exec python3 -B board.py --project demo serve --lang zh --open
