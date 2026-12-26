#!/bin/sh
# Render the checked-in board with its local KiCad models.
set -eu
cd "$(dirname "$0")/.."
cli="${KICAD_CLI:-$(command -v kicad-cli || echo /Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli)}"
cache="$(mktemp -d "${TMPDIR:-/tmp}/bubbleforge-render.XXXXXXXX")"
trap 'rm -rf "$cache"' EXIT
export HOME="$cache" XDG_CACHE_HOME="$cache" TMPDIR="$cache"
board=$PWD/hardware/BubbleForge
file=BubbleForge-3D
rotate=28,0,354
pivot=0,0,0
zoom=1.41
width=3840
height=2400
case "${1:-}" in
    --expansion96|--assembly)
        board=$PWD/hardware/expansion96/BubbleForge96
        file=BubbleForge96-3D
        if [ "$1" = --assembly ]; then
            file=Expansion96-Assembly
            rotate=38,0,352
            pivot=0,-34,0
            zoom=0.78
            width=3000
            height=3000
        else
            # Hide only the two external rack models for the controller detail.
            cp "$board.kicad_pro" "$cache/BubbleForge96.kicad_pro"
            ln -s "$PWD/hardware/expansion96/BubbleForge.3dshapes" "$cache/"
            sed '/^(model .*ExpansionPod[.]wrl/d; /^(model .*ExpansionFrame[.]wrl/d' "$board.kicad_pcb" >"$cache/BubbleForge96.kicad_pcb"
            board="$cache/BubbleForge96"
        fi ;;
    "") ;;
    *) echo "Usage: $0 [--expansion96|--assembly]" >&2; exit 2 ;;
esac
"$cli" pcb render --width "${WIDTH:-$width}" --height "${HEIGHT:-$height}" \
    --rotate "$rotate" --pivot "${PIVOT:-$pivot}" --zoom "${ZOOM:-$zoom}" --floor --background opaque --quality "${QUALITY:-high}" \
    --output "${OUTPUT:-docs/$file.png}" "$board.kicad_pcb"
