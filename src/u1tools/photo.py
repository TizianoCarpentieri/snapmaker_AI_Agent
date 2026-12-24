"""Shape generation is replaceable. All engines return the same raw GLB for CPU processing."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from u1tools import trellis
from u1tools.doctor import collect
from u1tools.iojson import emit
from u1tools.packs import python_in
from u1tools.paths import repo_root
from u1tools.profile import load_profile
from u1tools.routing import ENGINES, route

VIEWS = ("front", "right", "back", "left")


def _prepare(path: Path, dest: Path | None = None) -> str:
    """Fingerprint exactly the input we decode. Strip metadata, including GPS, on staged copies."""
    from PIL import Image, ImageOps

    if path.stat().st_size > 64 * 1024**2:
        raise ValueError(f"{path.name} exceeds 64 MiB")
    data = path.read_bytes()
    with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as opened:
        if opened.width * opened.height > 50_000_000 or getattr(opened, "is_animated", False):
            raise ValueError("Use a still photo up to 50 megapixels.")
        rgba = ImageOps.exif_transpose(opened).convert("RGBA")
        if not rgba.getchannel("A").getbbox():
            raise ValueError("Completely transparent image.")
        if dest is not None:
            rgba.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            rgba.info.clear()
            rgba.save(dest)
    return hashlib.sha256(data).hexdigest()


def _normalize_cutouts(job: Path) -> list[str]:
    """Normalize trellis-cli --dump-bg outputs (raw_cutout*.png) to ai3d/cutout*.png without data loss."""
    cutouts: list[Path] = []
    for src in sorted(job.glob("raw_cutout*.png")):
        suffix = src.name.removeprefix("raw_cutout")
        dest = job / f"cutout{suffix}"
        if not dest.exists():
            src.replace(dest)
            cutouts.append(dest)
        else:
            cutouts.append(src)
    for existing in sorted(job.glob("cutout*.png")):
        if existing not in cutouts:
            cutouts.append(existing)
    return [str(p) for p in sorted(cutouts, key=lambda p: p.name)]


def _generate(args, root: Path, job: Path, images: list[str]) -> None:
    env = root / ".venv-ai3d"
    cloud = args.engine == "fal-meshy"
    use_post = False
    exe = None
    if cloud:
        if not args.allow_paid_cloud:
            raise ValueError("Cloud generation requires --allow-paid-cloud.")
        command = [str(python_in(env)), "-I", str(Path(__file__).with_name("ai3d_cloud.py").resolve()),
                   "--allow-paid-cloud", *images]
    else:
        exe = trellis.binary(env)
        if not exe:
            raise ValueError("Missing trellis-cli. Run u1 setup-pack ai3d-local.")
        info = trellis.probe(exe)
        use_post = bool(info.get("dump_post")) and args.engine in {"trellis2", "pixal3d"}
        coarse = str(args.coarse_mesh.resolve()) if getattr(args, "coarse_mesh", None) else None
        dump_bg = bool(getattr(args, "dump_bg", False) and info.get("dump_bg"))
        command = trellis.command(
            exe, env, images, args.resolution, args.seed,
            dump_post="raw.post" if use_post else None,
            model=args.engine,
            fov=getattr(args, "fov", None),
            dump_bg=dump_bg,
            coarse_mesh=coarse,
            d3d_steps=getattr(args, "d3d_steps", None),
            d3d_cfg=getattr(args, "d3d_cfg", None),
            d3d_max_tokens=getattr(args, "d3d_max_tokens", None),
        )
    child_env = {k: v for k, v in os.environ.items()
                 if k.upper() not in {"PRINTER_API_KEY", "SNAPMAKER_U1_API_KEY", "FAL_KEY", "PYTHONPATH"}}
    if cloud:
        child_env["FAL_KEY"] = os.environ["FAL_KEY"]
    else:
        child_env = trellis.runtime_env(child_env)
    try:
        proc = subprocess.run(command, cwd=job, stdout=sys.stderr, env=child_env,
                              timeout=1500 if cloud else 7200)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Engine timed out. Check fal history before any paid retry." if cloud
                         else "Local generation timed out. Check VRAM and try --resolution 512.") from exc
    if use_post:
        post_file = job / "raw.post"
        if proc.returncode or not post_file.is_file():
            raise ValueError("Local engine failed. Check stderr, GPU driver, VRAM and weights.")
        try:
            trellis.post_to_glb(
                post_file, job / "raw.glb",
                qem_bin=trellis.post_replay_binary(exe),
                y_up=(args.engine == "pixal3d"),
            )
        finally:
            post_file.unlink(missing_ok=True)
    if proc.returncode or not (job / "raw.glb").is_file():
        raise ValueError("Cloud worker failed. Check stderr and fal history before retrying." if cloud
                         else "Local engine failed. Check stderr, GPU driver, VRAM and weights.")
    _normalize_cutouts(job)


def process(raw: Path, out: Path, height: float, cut: float, keep: bool, profile,
            *, solidify: bool = False, level_tilt: bool = False,
            target_faces: int | None = None, qem_bin: Path | None = None) -> dict:
    from u1tools.dfam import validate_mesh
    from u1tools.mesh import load_mesh, process_photo, split_bodies
    from u1tools.preview import render_views

    stl = out / "part.stl"
    mesh = process_photo(
        raw, stl, height_mm=height, cut_mm=cut, keep_parts=keep,
        solidify=solidify, level_tilt=level_tilt, target_faces=target_faces, qem_bin=qem_bin,
    )
    review_source = stl
    parts = None
    if keep and mesh["input_bodies"] > 1:
        # A detached detail deserves its own wall sampling budget even when all parts use T0.
        parts = split_bodies(load_mesh(stl), stl, out / "bodies", profile)
        review_source = Path(parts["toolmap"])
    preview = render_views(review_source, out / "preview", ["iso", "front", "right", "rear", "left", "top", "bottom"])
    dfam = validate_mesh(review_source, profile=profile)
    if parts and parts["overlapping_bodies"]:
        dfam["ok"] = False
        dfam.setdefault("issues", []).append({"code": "overlapping_bodies", "severity": "error",
                                              "detail": parts["overlapping_bodies"]})
    (out / "dfam.json").write_text(json.dumps(dfam, indent=2), encoding="utf-8")
    ok = preview["ok"] and dfam["ok"]
    return {
        "ok": ok, "mesh": mesh, "parts": parts, "preview": preview, "dfam": dfam, "review_required": True,
        "next": ("Review all views, removed bodies and DfAM warnings with the user before u1 handoff."
                 if ok else "Inspect preview and DfAM. Repair the saved geometry before handoff."),
    }


def run(args: argparse.Namespace, root: Path) -> dict:
    count = len(args.images)
    if count not in (1, 3, 4):
        raise ValueError("Use one photo or front, right, back and optionally left, in that order.")
    if not math.isfinite(args.height_mm) or args.height_mm <= 0 or not math.isfinite(args.cut_mm) or args.cut_mm <= 0:
        raise ValueError("Height and flat-base cut must be finite and positive in mm.")
    if not 0 <= args.seed <= 2147483647:
        raise ValueError("Use a seed between 0 and 2147483647.")
    if args.allow_paid_cloud and args.engine != "fal-meshy":
        raise ValueError("Paid cloud requires explicit --engine fal-meshy.")
    if args.engine == "fal-meshy" and not args.allow_paid_cloud and not args.dry_run:
        raise ValueError("Uploading cutouts and incurring charges requires --allow-paid-cloud.")
    status = collect(root)
    profile, _, _ = load_profile(root)
    if args.height_mm > profile.safe_bed_mm[2]:
        raise ValueError(f"Height exceeds the active safe Z limit ({profile.safe_bed_mm[2]} mm).")
    choice = route("organic" if args.concept else "photo", status, count, args.engine)
    hashes = {name: _prepare(path) for name, path in zip(VIEWS, args.images)}
    if len(set(hashes.values())) != count:
        raise ValueError("Each view must be a different image.")
    approval = (hashes["front"] if count == 1 else
                hashlib.sha256("".join(hashes.values()).encode("ascii")).hexdigest())
    meta = {
        "engine": args.engine, "shape_only": True, "images_sha256": hashes, "concept": args.concept,
        "height_mm": args.height_mm, "cut_mm": args.cut_mm, "keep_parts": args.keep_parts,
        "printer": profile.name, "nozzle_mm": profile.nozzle_mm,
    }
    if args.engine in {"trellis2", "pixal3d", "direct3d"}:
        meta.update(seed=args.seed, resolution=args.resolution, weights_revision=trellis.WEIGHTS_REV)
        if getattr(args, "fov", None) is not None:
            meta["fov"] = args.fov
        if getattr(args, "solidify", False):
            meta["solidify"] = True
            meta["level_tilt"] = bool(getattr(args, "level_tilt", False))
        if getattr(args, "target_faces", None) is not None:
            meta["target_faces"] = args.target_faces
        if getattr(args, "coarse_mesh", None) is not None:
            meta["coarse_mesh"] = str(args.coarse_mesh)
        if getattr(args, "d3d_steps", None) is not None:
            meta["d3d_steps"] = args.d3d_steps
        if getattr(args, "d3d_cfg", None) is not None:
            meta["d3d_cfg"] = args.d3d_cfg
        if getattr(args, "d3d_max_tokens", None) is not None:
            meta["d3d_max_tokens"] = args.d3d_max_tokens
    elif args.engine == "pixal3d-mv":
        meta.update(
            seed=args.seed,
            resolution=args.resolution,
            consistency_policy=getattr(args, "consistency_policy", "report_only"),
            estimate_cameras=bool(getattr(args, "estimate_cameras", False)),
        )
        if getattr(args, "cameras", None) is not None:
            meta["cameras"] = str(args.cameras)
        if getattr(args, "fov", None) is not None:
            meta["fov"] = args.fov
        if getattr(args, "solidify", False):
            meta["solidify"] = True
            meta["level_tilt"] = bool(getattr(args, "level_tilt", False))
        if getattr(args, "target_faces", None) is not None:
            meta["target_faces"] = args.target_faces
    if args.dry_run:
        return {"ok": True, "dry_run": True, "route": choice, "input": meta, "approval_sha256": approval}
    if args.concept and args.approved_sha256 != approval:
        raise ValueError("Show the concept, obtain approval and supply --approved-sha256 from --dry-run.")
    if not choice["ready"]:
        raise ValueError(f"{choice['required_tier']} unavailable. Check u1 doctor and {choice['setup']}.")
    out = args.dir.resolve()
    job = out / "ai3d"
    if any((out / item).exists() for item in ("part.stl", "part.3mf", "preview", "dfam.json", "ai3d", "bodies")):
        raise ValueError("Output already contains a job. Choose a new directory to preserve previous results.")
    job.mkdir(parents=True)
    names = []
    for view, path in zip(VIEWS, args.images):
        name = f"{view}.png"
        if _prepare(path, job / name) != hashes[view]:
            raise ValueError("Input changed after review. Recheck the photos.")
        names.append(name)
    (job / "job.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    mv_report = None
    if args.engine == "pixal3d-mv":
        from u1tools.pixal3d_mv import prepare_and_reconstruct

        if args.resolution not in (1024, 1536):
            raise ValueError("pixal3d-mv supports --resolution 1024 or 1536.")
        az_str = getattr(args, "azimuths", None)
        az = [float(x.strip()) for x in az_str.split(",") if x.strip()] if az_str else None
        mv_report = prepare_and_reconstruct(
            images=[job / n for n in names],
            out_dir=out,
            root=root,
            cameras_manifest=getattr(args, "cameras", None),
            estimate_cameras=bool(getattr(args, "estimate_cameras", False)),
            azimuths_deg=az,
            elevation_deg=float(getattr(args, "elevation", 0.0) or 0.0),
            hfov_deg=float(args.fov) if getattr(args, "fov", None) is not None else 40.0,
            consistency_policy=getattr(args, "consistency_policy", "report_only"),
            resolution=int(args.resolution),
            seed=int(args.seed),
            decimation_target=int(args.target_faces) if getattr(args, "target_faces", None) else 1_000_000,
        )
        if mv_report.get("status") == "needs_2d_fix":
            return {"ok": True, "input": meta, **mv_report}
    else:
        _generate(args, root, job, names)
    raw = job / "raw.glb"
    cutouts = _normalize_cutouts(job)
    qem_bin = trellis.post_replay_binary(trellis.binary(root / ".venv-ai3d"))
    result = process(
        raw, out, args.height_mm, args.cut_mm, args.keep_parts, profile,
        solidify=bool(getattr(args, "solidify", False)),
        level_tilt=bool(getattr(args, "level_tilt", False)),
        target_faces=getattr(args, "target_faces", None),
        qem_bin=qem_bin,
    )
    payload = {"raw": str(raw), "input": meta, **result}
    if mv_report is not None:
        payload["mv"] = mv_report
    if cutouts:
        payload["cutout"] = cutouts[0]
        payload["cutouts"] = cutouts
    return payload


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="u1 photo", allow_abbrev=False)
    p.add_argument("images", nargs="+", type=Path, help="front [right back [left]] PNG/JPEG/WebP")
    p.add_argument("-d", "--dir", required=True, type=Path)
    p.add_argument("--height-mm", required=True, type=float, help="final height after cutting")
    p.add_argument("--cut-mm", type=float, default=0.6, help="trim and cap bottom at final scale")
    p.add_argument("--keep-parts", action="store_true", help="keep detached details for inspection and split")
    p.add_argument("--engine", choices=ENGINES, default="trellis2")
    p.add_argument("--resolution", type=int, choices=(512, 1024, 1536), default=1024, help="local only")
    p.add_argument("--seed", type=int, default=42, help="local only")
    p.add_argument("--fov", type=float, help="camera horizontal FoV in degrees (e.g. 30 for telephoto pixal3d)")
    p.add_argument("--dump-bg", action="store_true", help="save BiRefNet foreground cutout in ai3d/cutout.png")
    p.add_argument("--solidify", action="store_true", help="fill hollow narrow-band DC shell losslessly")
    p.add_argument("--level-tilt", action="store_true", help="level a slightly tilted base during --solidify")
    p.add_argument("--target-faces", type=int, help="optional GPU/C++ QEM decimation face target (e.g. 1200000)")
    p.add_argument("--coarse-mesh", type=Path, help="coarse mesh input for direct3d refinement")
    p.add_argument("--d3d-steps", type=int, help="Direct3D-V3 sampling steps (e.g. 14)")
    p.add_argument("--d3d-cfg", type=float, help="Direct3D-V3 guidance scale (e.g. 5.0)")
    p.add_argument("--d3d-max-tokens", type=int, help="Direct3D-V3 token cap (<65535, default 56000 at >=1024)")
    p.add_argument("--cameras", type=Path, help="Known P0/P1 camera manifest JSON (pixal3d-mv)")
    p.add_argument("--estimate-cameras", action="store_true", help="Estimate cameras/depth via MapAnything (pixal3d-mv)")
    p.add_argument("--azimuths", help="Comma-separated turnaround azimuths in degrees (pixal3d-mv)")
    p.add_argument("--elevation", type=float, default=0.0, help="Turnaround elevation in degrees (pixal3d-mv)")
    p.add_argument(
        "--consistency-policy",
        choices=("report_only", "mask_or_exclude", "propose_2d_fix"),
        default="report_only",
        help="Multi-view consistency conflict policy (pixal3d-mv)",
    )
    p.add_argument("--concept", action="store_true", help="require approval of a generated concept")
    p.add_argument("--approved-sha256")
    p.add_argument("--allow-paid-cloud", action="store_true", help="consent to upload and billing for this job")
    p.add_argument("--dry-run", action="store_true", help="inspect only, no writes, inference or upload")
    args = p.parse_args(argv)
    try:
        result = run(args, repo_root())
    except Exception as exc:
        result = {"ok": False, "error": str(exc)}
    return emit({"tool": "u1-photo", **result})
