#!/bin/sh
# Render the checked-in board with its local KiCad models.
set -eu
cd "$(dirname "$0")/.."
cli="${KICAD_CLI:-$(command -v kicad-cli || echo /Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli)}"
cache="$(mktemp -d "${TMPDIR:-/tmp}/bubbleforge-render.XXXXXXXX")"
trap 'rm -rf "$cache"' EXIT
export HOME="$cache" XDG_CACHE_HOME="$cache" TMPDIR="$cache"
"$cli" pcb render --width "${WIDTH:-3840}" --height "${HEIGHT:-2400}" \
    --rotate '28,0,354' --zoom 1.41 --floor --background opaque --quality "${QUALITY:-high}" \
    --output "${OUTPUT:-docs/BubbleForge-3D.png}" "$PWD/hardware/BubbleForge.kicad_pcb"
