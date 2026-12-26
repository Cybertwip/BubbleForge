#!/bin/sh
# Intel macOS release host. The other two targets use GNU cross-linkers.
set -eu
cd "$(dirname "$0")/.."
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER="${CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER:-x86_64-linux-gnu-gcc}"
export CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER="${CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER:-x86_64-w64-mingw32-gcc}"
cargo build --release --locked --bin bubbleforge \
    --target x86_64-apple-darwin \
    --target x86_64-pc-windows-gnu \
    --target x86_64-unknown-linux-gnu
