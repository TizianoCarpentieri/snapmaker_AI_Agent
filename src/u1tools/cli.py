from __future__ import annotations

import sys

from u1tools.iojson import emit


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in {"-h", "--help", "help"}:
        sys.stdout.write(
            "u1 — Universal 3D Printing AI Agent CLI (JSON on stdout, logs on stderr)\n\n"
            "  u1 doctor                 environment & readiness check\n"
            "  u1 route cad|organic|photo|mesh [--views 1|3|4] [--engine ...] [--need-slice]\n"
            "  u1 setup-pack core|cad|mesh-edit|ai3d-local|ai3d-cloud [--dry-run]\n"
            "  u1 concept DESCRIPTION    prepare a printable sculpture brief for an image generator\n"
            "  u1 photo FRONT [RIGHT BACK [LEFT]] -d DIR --height-mm H [--dry-run]\n"
            "  u1 mesh inspect|repair|scale|cut|boolean|voxel|split ...\n"
            "  u1 discover               detect slicers, presets, and local setup (read-only)\n"
            "  u1 init [--preset ID ...] configure active printer profile (.u1/profile.json)\n"
            "  u1 profile show|list-presets|set ...\n"
            "  u1 profiles list|flatten|sync ...\n"
            "  u1 compile SRC [-o OUT]\n"
            "  u1 preview SRC [-d DIR] [--views iso,top,front,right]\n"
            "  u1 eval benchmark|compare ...  objective 2D/3D pinhole evaluation (P0)\n"
            "  u1 mv-check MANIFEST [-d DIR]  multi-view consistency check & 2D fix guides (P1)\n"
            "  u1 mv-reconstruct IMGS -d DIR  camera-aware Pixal3D MV + MapAnything (P1)\n"
            "  u1 dfam SRC [--allow-full-bed]\n"
            "  u1 assemble TOOLMAP.json -o OUT.3mf\n"
            "  u1 handoff STL_OR_TOOLMAP -d models/nome [--tool T0 --material PLA] [--part ...]\n"
            "  u1 publish-pack MODEL -d DIR [--slug S --gcode G --etsy-auto-qem --bundle-zip Z]\n"
            "  u1 open FILE.3mf          open in configured slicer GUI\n"
            "  u1 slice MODEL -d DIR [--machine M --process P --filament F --set K=V ...]\n"
            "  u1 check-gcode FILE       validate .gcode / .gcode.3mf safety & human summary\n"
            "  u1 compare-slices FILE FILE ... [--approved FILE]...\n"
            "  u1 printer status|files|snapshot|upload|preflight|start ...\n"
        )
        return 0

    cmd, rest = argv[0], argv[1:]
    if cmd == "setup-pack":
        from u1tools.packs import main as m
        return m(rest)
    if cmd == "route":
        from u1tools.routing import main as m
        return m(rest)
    if cmd == "concept":
        from u1tools.routing import concept as m
        return m(rest)
    if cmd in {"photo", "image-to-3d"}:
        from u1tools.photo import main as m
        return m(rest)
    if cmd == "mesh":
        from u1tools.mesh import main as m
        return m(rest)
    if cmd == "doctor":
        from u1tools.doctor import main as m
        return m(rest)
    if cmd == "discover":
        from u1tools.discover import main_discover as m
        return m(rest)
    if cmd == "init":
        from u1tools.discover import main_init as m
        return m(rest)
    if cmd == "profile":
        from u1tools.profile import main as m
        return m(rest)
    if cmd == "profiles":
        from u1tools.profiles_flatten import main as m
        return m(rest)
    if cmd == "compile":
        from u1tools.compile import main as m
        return m(rest)
    if cmd == "preview":
        from u1tools.preview import main as m
        return m(rest)
    if cmd == "eval":
        from u1tools.eval3d import main as m
        return m(rest)
    if cmd == "mv-check":
        from u1tools.mv_consistency import main as m
        return m(rest)
    if cmd == "mv-reconstruct":
        from u1tools.pixal3d_mv import main as m
        return m(rest)
    if cmd == "dfam":
        from u1tools.dfam import main as m
        return m(rest)
    if cmd == "assemble":
        from u1tools.assemble import main as m
        return m(rest)
    if cmd == "handoff":
        from u1tools.assemble import main_handoff as m
        return m(rest)
    if cmd == "publish-pack":
        from u1tools.publish_pack import main as m
        return m(rest)
    if cmd == "open":
        from u1tools.open_orca import main as m
        return m(rest)
    if cmd == "slice":
        from u1tools.slice import main as m
        return m(rest)
    if cmd == "check-gcode":
        from u1tools.gcode_check import main as m
        return m(rest)
    if cmd == "compare-slices":
        from u1tools.compare_slices import main as m
        return m(rest)
    if cmd == "printer":
        from u1tools.moonraker import main as m
        return m(rest)
    return emit({"ok": False, "error": f"unknown command {cmd}", "hint": "u1 --help"})


if __name__ == "__main__":
    raise SystemExit(main())
