"""Pinned, shape-only trellis.cpp runtime. No torch or CUDA imports in the core."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

RELEASE = "v0.8.1"
MULTIVIEW = "6b9d57fb556641497e5b1e09a4b6b021e9c551c5"
REPO = "https://github.com/pwilkin/trellis.cpp"
WEIGHTS_REV = "b351a711f70feb136c98297c501a69b28586e594"
WEIGHTS_URL = f"https://huggingface.co/ilintar/trellis2-gguf/resolve/{WEIGHTS_REV}"
# Bytes and LFS SHA-256. No texture flows, encoder, or PBR decoder.
WEIGHTS = {
    "birefnet": (882749024, "10c5dd4dcac904cf81c9a16180eb66f167dd52ab55867f54a44567b0b2babbc1"),
    "dinov3": (606773440, "b2e84087aebeb06440da4f5970413153f7f27f71ede7bab993e82accd839d936"),
    "shape_dec": (948745344, "d3230b649031b55728da2d8818f092eab9ad6f1e72fd01f6cbff6bfada5d7d47"),
    "shape_flow_512": (2586636032, "fef397f3600e2fab327a98b3edd3cc8377e9741eef870f3ea3f40235875828fb"),
    "shape_flow_1024": (2586636032, "7d0e9903bf132a5d78f289eaa2fa4050bcd52c689716406cbf66b76cdfa4656c"),
    "ss_dec": (147379392, "2790b5eecb261cc877d9bf175ce2bd6dd48cd65be8c042c5f5bc023dfca01cf7"),
    "ss_flow": (2586488480, "1dfbef1b80ddea422a6189ff9ac29a244c4482cfbaa01870a0c0ea76d3fb9ae6"),
}
# The upstream cuda12 archives only target SM 60/61/70. SM 86 is in cuda (13.1).
ARCHIVES = {
    "win32": ("trellis-cuda-windows-x64.zip", 715040905,
              "d2ea7b57174d3bff438064faf0b5fbcc55c29c31e6bba5f41030936fa366ed48"),
    "linux": ("trellis-cuda-linux-x64.tar.gz", 715328705,
              "5257d222a7a4becb9a125aa80b24328f91da22987777d86b312bad4ab237edae"),
}
EXE = "trellis-cli.exe" if os.name == "nt" else "trellis-cli"


def driver_too_old(devices: list[dict]) -> bool:
    major = [gpu.get("driver", "").split(".")[0] for gpu in devices]
    return bool(major) and all(v.isdigit() and int(v) < 580 for v in major)


def weights_dir(env: Path) -> Path:
    return env / "weights" / WEIGHTS_REV[:12]


def missing_weights(env: Path) -> list[str]:
    base = weights_dir(env)
    return [name for name, (size, _) in WEIGHTS.items()
            if not (base / f"{name}.gguf").is_file() or (base / f"{name}.gguf").stat().st_size != size]


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(url: str, dest: Path, size: int, sha256: str) -> None:
    """Verify both cached and fresh files. Resume interrupted large transfers when supported."""
    import requests

    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size == size and _digest(dest) == sha256:
        return
    partial = dest.with_name(dest.name + ".partial")
    offset = partial.stat().st_size if partial.is_file() else 0
    offset = offset if offset < size else 0
    print(f"Downloading {dest.name} ({size / 1e6:.0f} MB)", file=sys.stderr, flush=True)
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    with requests.get(url, headers=headers, stream=True, timeout=(20, 120)) as response:
        response.raise_for_status()
        append = response.status_code == 206 and offset > 0
        with partial.open("ab" if append else "wb") as stream:
            for chunk in response.iter_content(2**20):
                if stream.tell() + len(chunk) > size:
                    raise ValueError(f"Oversized download: {dest.name}")
                stream.write(chunk)
    if partial.stat().st_size != size or _digest(partial) != sha256:
        partial.unlink()
        raise ValueError(f"Size or SHA-256 mismatch: {dest.name}")
    partial.replace(dest)


def _build(env: Path) -> Path:
    # v0.8.1 predates --view. Compile a pinned snapshot only when requested.
    src = env / ("src-" + MULTIVIEW[:8])
    build = src / "build"
    src.mkdir(exist_ok=True)
    commands = [
        ["git", "init", "-q"],
        ["git", "fetch", "--depth=1", REPO + ".git", MULTIVIEW],
        ["git", "checkout", "--detach", MULTIVIEW],
        ["git", "submodule", "update", "--init", "--recursive", "--depth=1"],
        ["cmake", "-S", ".", "-B", "build", "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
         "-DGGML_CUDA=ON", "-DCMAKE_CUDA_ARCHITECTURES=native", "-DGGML_OPENMP=OFF",
         "-DTRELLIS_WEBP=OFF"],
        ["cmake", "--build", "build", "--target", "trellis-cli", "--parallel", "4"],
    ]
    for cmd in commands:
        subprocess.run(cmd, check=True, cwd=src, stdout=sys.stderr)
    return build / EXE


def _prebuilt(env: Path) -> Path:
    name, size, digest = ARCHIVES[sys.platform]
    archive = env / name
    download(f"{REPO}/releases/download/{RELEASE}/{name}", archive, size, digest)
    dest = env / ("runtime-" + RELEASE)
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    else:
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(dest, filter="data")
    return next(dest.rglob(EXE), dest / EXE)


def binary(env: Path) -> Path | None:
    override = os.getenv("U1_TRELLIS_BIN", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    for path in (env / ("src-" + MULTIVIEW[:8]) / "build" / EXE, env / ("runtime-" + RELEASE) / EXE):
        if path.is_file():
            return path
    return next((env / ("runtime-" + RELEASE)).rglob(EXE), None)


def probe(executable: Path | None) -> dict:
    info = {"path": str(executable) if executable else None, "ok": False, "multiview": False}
    if not executable or not executable.is_file():
        return info
    try:
        proc = subprocess.run([str(executable), "--help"], capture_output=True, timeout=15,
                              text=True, errors="replace")
        help_text = proc.stdout + proc.stderr
        info.update(ok=proc.returncode == 0 and "--no-texture" in help_text and "--require-gpu" in help_text,
                    multiview="--view " in help_text)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return info


def install(env: Path, multiview: bool) -> dict:
    exe = binary(env)
    if not os.getenv("U1_TRELLIS_BIN"):
        if multiview:
            exe = _build(env)
        elif not probe(exe)["ok"]:
            exe = _prebuilt(env)
    info = probe(exe)
    if not info["ok"] or (multiview and not info["multiview"]):
        raise ValueError("trellis-cli --help failed or lacks required flags. Check runtime libraries and --view.")
    base = weights_dir(env)
    for name, (size, digest) in WEIGHTS.items():
        download(f"{WEIGHTS_URL}/{name}.gguf", base / f"{name}.gguf", size, digest)
    return info


def command(executable: Path, env: Path, images: list[str], resolution: int, seed: int) -> list[str]:
    # Relative PNG names avoid Windows drive letters in the PATH:AZ syntax.
    args = [str(executable), images[0], "raw.glb", "--models", str(weights_dir(env)),
            "--no-texture", "--require-gpu", "--res", str(resolution), "--seed", str(seed)]
    for index, image in enumerate(images[1:], 1):
        args += ["--view", f"{image}:{index * 90}"]
    return args
