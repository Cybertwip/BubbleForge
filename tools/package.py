#!/usr/bin/env python3
"""Package the release binaries from tools/build.sh on macOS, plus the KiCad project."""

import hashlib
import os
from pathlib import Path
import plistlib
import shutil
import struct
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
BUILD = ROOT / "build"
ASSETS = ROOT / "assets"
TARGET = ROOT / os.environ.get("CARGO_TARGET_DIR", "target")
TITLE = "Bubble Forge SIM"
VERSION = "0.38.0"


def put(src, dest):
    dest.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(src, dest)
    dest.chmod(0o755)


def zip_files(platform, files):
    archive = DIST / f"BubbleForge-{platform}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as f:
        for src, rel in files:
            f.write(src, rel)
    with zipfile.ZipFile(archive) as f:
        bad = f.testzip()
        if bad:
            raise RuntimeError(f"Invalid member {bad} in {archive}")
    return archive


def icns(dest):
    # Native and Retina sizes. ICNS uses big-endian lengths including each header.
    icons = bytearray()
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        for name, side in [
            (b"icp4", 16),
            (b"ic11", 32),
            (b"icp5", 32),
            (b"ic12", 64),
            (b"ic07", 128),
            (b"ic13", 256),
            (b"ic08", 256),
            (b"ic14", 512),
            (b"ic09", 512),
            (b"ic10", 1024),
        ]:
            icon = Path(tmp) / f"{side}.png"
            if not icon.exists():
                subprocess.run(
                    ["sips", "-z", str(side), str(side), ASSETS / "bubbleforge.png", "--out", icon],
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
            data = icon.read_bytes()
            icons += struct.pack(">4sI", name, len(data) + 8) + data
    dest.write_bytes(struct.pack(">4sI", b"icns", len(icons) + 8) + icons)


def mac():
    bundle = DIST / f"{TITLE}.app"
    contents = bundle / "Contents"
    res = contents / "Resources"
    res.mkdir(exist_ok=True, parents=True)
    exe = contents / "MacOS" / "bubbleforge"
    put(TARGET / "x86_64-apple-darwin/release/bubbleforge", exe)
    icns(res / "BubbleForge.icns")
    plist = dict(
        CFBundleName=TITLE,
        CFBundleDisplayName=TITLE,
        CFBundleExecutable="bubbleforge",
        CFBundleIdentifier="com.cybertwip.bubbleforge",
        CFBundleIconFile="BubbleForge.icns",
        CFBundlePackageType="APPL",
        CFBundleShortVersionString=VERSION,
        CFBundleVersion="38",
        NSHighResolutionCapable=True,
    )
    (contents / "Info.plist").write_bytes(plistlib.dumps(plist))
    subprocess.run(["plutil", "-lint", contents / "Info.plist"], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", bundle], check=True)
    subprocess.run(["codesign", "--verify", "--strict", bundle], check=True)
    # Verify that the signed executable can run without access to checkout files.
    with tempfile.TemporaryDirectory(dir=BUILD) as scratch:
        subprocess.run([exe, "--check"], cwd=scratch, check=True)
    return zip_files(
        "macOS",
        [
            (p, p.relative_to(DIST))
            for p in sorted(contents.rglob("*"))
            if p.is_file() and p.name != ".DS_Store"
        ],
    )


def linux():
    folder = DIST / "BubbleForge-Linux"
    put(TARGET / "x86_64-unknown-linux-gnu/release/bubbleforge", folder / "bubbleforge")
    shutil.copyfile(ASSETS / "bubbleforge.png", folder / "bubbleforge.png")
    (folder / "README.txt").write_text(
        f"{TITLE} {VERSION} for x86-64 Linux\n\n"
        "Run ./bubbleforge on a desktop with X11 or XWayland and OpenGL.\n"
        "Run ./bubbleforge --check for the headless self-test.\n"
        "The application simulates assumed hardware. No equipment is connected.\n"
    )
    archive = DIST / "BubbleForge-Linux.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for p in ["bubbleforge", "bubbleforge.png", "README.txt"]:
            tar.add(folder / p, arcname=folder.name + "/" + p)
    with tarfile.open(archive) as tar:
        if not tar.getmember(folder.name + "/bubbleforge").mode & 0o111:
            raise RuntimeError("Linux executable bit missing")
    return archive


def windows():
    exe = DIST / f"{TITLE}.exe"
    put(TARGET / "x86_64-pc-windows-gnu/release/bubbleforge.exe", exe)
    return zip_files("Windows", [(exe, exe.name)])


def web():
    """A local Return 5 server with no numerical or array dependencies."""
    if (ROOT / "index.html").read_bytes() != (ROOT / "index_template.html").read_bytes():
        raise RuntimeError("The web UI needs a refresh with python3 make_ui.py")
    paths = [
        "server.py", "index.html", "assets/bubbleforge.svg", "assets/simulator.css",
        "assets/return5.css", "assets/return5.js", "assets/return5.json",
        "research/return5_sequence.json", "docs/Return5.pdf", "docs/Return5-3D.png",
        "assets/return5b.json", "docs/Return5B.pdf", "docs/Return5B-3D.png",
        "hardware/return5b/connections.csv", "hardware/return5b/BOM.csv",
        "hardware/return5/connections.csv", "hardware/return5/BOM.csv",
    ]
    start = BUILD / "web-start.txt"
    start.write_text(
        f"{TITLE} {VERSION} · Return 5\n\n"
        "Extract the full folder. In that folder run python3 server.py (Windows: py server.py).\n"
        "Open http://127.0.0.1:8765/ in your browser. Press Ctrl+C to stop the local server.\n"
        "Python 3.10 or newer is sufficient. No other packages are required.\n"
        "Rev B starts with two charged stores and stops before the next pulse would cross cutoff.\n"
        "Choose Theory for the ideal limit. No hardware is connected.\n",
        encoding="utf-8",
    )
    files = [(ROOT / name, "BubbleForge-Web/" + name) for name in paths]
    return zip_files("Web", files + [(start, "BubbleForge-Web/README.txt")])


def kicad():
    paths = [
        "docs/BubbleForge.pdf",
        "docs/BubbleForge96.pdf",
        "docs/BubbleForge96-3D.png",
        "docs/Expansion96-Assembly.png",
        "docs/Expansion96.svg",
        "docs/Expansion96.md",
        "docs/Expansion96.png",
        "docs/Wiring96.png",
        "docs/Return5B.pdf", "docs/Return5B-3D.png", "docs/Return5BWiring.png",
        "assets/return5b.json", "tools/return5b.py", "tools/return5b_board.py",
        "circuits/Return5B.cir", "tests/test_return5b.py", "research/return5b_corners.csv",
        "docs/Return5.pdf",
        "docs/Return5-3D.png",
        "docs/Return5.png",
        "docs/Return5LowLoss.png",
        "docs/Return5RevA.png",
        "docs/Return5Wiring.png",
        "docs/Array.md",
        "docs/Dashboard.png",
        "docs/DashboardWeb.png",
        "docs/Return5.md",
        "assets/return5.json",
        "circuits/Return5.cir",
        "tools/return5.py",
        "tools/return5_sequence.py",
        "research/return5_sequence.json",
        "tools/return5_board.py",
        "tools/return5_export.py",
        "tools/return5_measure.py",
        "tools/expansion_diagram.py",
        "tools/expansion_hardware.py",
        "tools/expansion_rack.py",
        "physics/__init__.py",
        "physics/receiver.py",
        "tests/test_expansion_hardware.py",
        "tests/test_expansion_rack.py",
        "tests/test_return5.py",
        "docs/BubbleForge-3D.png",
        *(p.relative_to(ROOT) for prefix in ("Energy", "Feed")
          for p in sorted((ROOT / "docs").glob(prefix + "*.svg"))),
        "research/expansion_targets.json",
        "docs/Expansion.png",
        "docs/ExpansionCapillary.png",
        "docs/Expansion.md",
        "assets/expansion.json",
        "docs/Field.png",
        "docs/Acoustics.md",
        "research/field_check.json",
        "docs/Feed.png",
        "README.md",
        "tools/check_hardware.py",
        "tools/build_hardware.py",
        "tools/forge_sheet.py",
        "tools/forge_models.py",
        "tools/render_hardware.sh",
    ]
    for rel in ["docs/Simulator.png", "docs/Wiring.png", "docs/Energy.png", "research/array_v032.json", "research/loss_study.json", "docs/LossStudy.svg", "README_v030.md"]:
        if (ROOT / rel).is_file():
            paths.append(rel)
    for p in sorted((ROOT / "hardware").rglob("*")):
        if p.is_file() and (
            p.suffix
            in {".kicad_sym", ".kicad_sch", ".kicad_pcb", ".kicad_pro", ".kicad_mod", ".wrl", ".csv", ".scad"}
            or p.name in {"fp-lib-table", "sym-lib-table", "power.json", "README.md"}
        ):
            paths.append(p.relative_to(ROOT))
    return zip_files("KiCad", [(ROOT / rel, rel) for rel in paths])


def main():
    BUILD.mkdir(exist_ok=True)
    DIST.mkdir(exist_ok=True)
    archives = [mac(), windows(), linux(), web(), kicad()]
    # Export only the two standalone low-voltage boards.
    from return5_export import CLI, export
    if shutil.which(CLI):
        archives.extend((export(), export(rev_b=True)))
    else:
        print("KiCad CLI unavailable. Skipping optional Return 5 prototype export.")
    with (DIST / "SHA256SUMS").open("w", encoding="ascii", newline="\n") as f:
        for archive in sorted(archives):
            print(f"{archive.name}  {archive.stat().st_size:,} bytes")
            f.write(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")


if __name__ == "__main__":
    main()
