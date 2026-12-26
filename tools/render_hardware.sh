#!/bin/sh
# Render the active Bubble Forge Rev B board with KiCad 9.
set -eu
cd "$(dirname "$0")/.."
cli="${KICAD_CLI:-$(command -v kicad-cli || echo /Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli)}"
if [ "$#" -ne 0 ]; then
    echo "Usage: $0" >&2
    exit 2
fi
"$cli" pcb render --width "${WIDTH:-1900}" --height "${HEIGHT:-1500}" \
    --rotate 345,0,355 --zoom "${ZOOM:-1.08}" --floor --background opaque --quality "${QUALITY:-high}" \
    --output "${OUTPUT:-docs/BubbleForge-3D.png}" "hardware/Bubble Forge.kicad_pcb"
