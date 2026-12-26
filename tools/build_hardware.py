#!/usr/bin/env python3
"""Regenerate archived array schematics and pin schedules without creating PCBs.

The 224-cell reference uses the default invocation. Pass --expansion96 for
the 96-cell schematic, schedule, and its separate mechanical rack model.
"""

if __name__ == "__main__":
    # forge_sheet writes the selected schematic, local symbols and pin maps.
    from forge_sheet import EXPANSION, ROOT

    if EXPANSION:
        from expansion_rack import emit_rack

        emit_rack(ROOT, ROOT / "BubbleForge.3dshapes")
