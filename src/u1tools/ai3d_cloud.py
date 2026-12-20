"""Private ai3d-cloud worker. Only cutouts go to fal, in one paid request."""
from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import os
from pathlib import Path
import re
import struct
import sys
import time
from urllib.parse import urlsplit


QUEUE = "https://queue.fal.run/fal-ai/meshy/v6/"
MAX_GLB = 256 * 1024 * 1024


def _cutouts(paths: list[Path]) -> list[str]:
    from PIL import Image

    cache = str(Path(sys.prefix) / "rembg")
    os.environ.update(U2NET_HOME=cache, REMBG_HOME=cache)
    session = None
    images = []
    for path in paths:
        if path.resolve().parent != Path.cwd() or path.suffix.lower() != ".png":
            raise ValueError("Expected a staged PNG")
        with Image.open(path, formats=["PNG"]) as source:
            if source.width * source.height > 16_000_000:
                raise ValueError("Input too large")
            rgba = source.convert("RGBA")
        area = rgba.width * rgba.height
        alpha = rgba.getchannel("A")
        if sum(alpha.histogram()[:16]) < area * 0.005:
            if session is None:
                import rembg

                session = rembg.new_session("isnet-general-use", providers=["CPUExecutionProvider"])
            alpha = rembg.remove(rgba.convert("RGB"), session=session, only_mask=True).convert("L")
        histogram = alpha.histogram()
        if sum(histogram[128:]) < area * 0.005 or sum(histogram[:16]) < area * 0.005:
            raise ValueError("Empty or opaque foreground mask")

        # A transparent PNG can retain the original photograph in its RGB channels.
        clean = Image.new("RGBA", rgba.size)
        clean.paste(rgba, mask=alpha.point(lambda x: 255 if x >= 16 else 0))
        clean.putalpha(alpha.point(lambda x: x if x >= 16 else 0))
        stream = io.BytesIO()
        clean.save(stream, format="PNG")
        images.append("data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii"))
    return images


def _fetch(method: str, url: str, *, deadline: float, limit: int, **kwargs) -> bytearray:
    import requests

    if time.monotonic() >= deadline:
        raise TimeoutError
    with requests.request(method, url, allow_redirects=False, timeout=(10, 60),
                          stream=True, **kwargs) as response:
        if not 200 <= response.status_code < 300:
            raise RuntimeError("Unexpected HTTP status")
        if int(response.headers.get("Content-Length", "0")) > limit:
            raise ValueError("Response too large")
        result = bytearray()
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if time.monotonic() >= deadline or len(result) + len(chunk) > limit:
                raise ValueError("Response exceeded limits")
            result.extend(chunk)
        return result


def _generate(images: list[str], key: str) -> None:
    deadline = time.monotonic() + 900
    auth = {"Authorization": f"Key {key}"}
    endpoint = "image-to-3d" if len(images) == 1 else "multi-image-to-3d"
    payload = {"image_url": images[0]} if len(images) == 1 else {"image_urls": images}
    payload.update(should_remesh=False, should_texture=False, enable_pbr=False)
    # fal's SDK can retry the submission itself. Never repeat a billable POST.
    job = json.loads(_fetch("POST", QUEUE + endpoint, deadline=deadline, limit=1 << 20,
                            json=payload, headers={
                                **auth, "X-Fal-No-Retry": "1", "X-Fal-Store-IO": "0",
                                "X-Fal-Request-Start-Timeout": "120",
                                "X-Fal-Object-Lifecycle-Preference": '{"expiration_duration_seconds":3600}',
                            }))

    def read_job(field: str) -> dict:
        url = job[field]
        if not url.startswith("https://queue.fal.run/"):
            raise ValueError("Unexpected queue host")
        return json.loads(_fetch("GET", url, headers=auth, deadline=deadline, limit=1 << 20))

    while True:
        status = read_job("status_url")["status"]
        if status == "COMPLETED":
            break
        if status not in {"IN_QUEUE", "IN_PROGRESS"}:
            raise RuntimeError("Unexpected job state")
        time.sleep(3)

    url = read_job("response_url")["model_glb"]["url"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not re.fullmatch(r"(?:[a-z0-9-]+\.)*fal\.media", parsed.netloc):
        raise ValueError("Unexpected model host")
    # Never forward the API key to the CDN.
    glb = _fetch("GET", url, deadline=deadline, limit=MAX_GLB)
    if len(glb) < 20 or struct.unpack_from("<4sII", glb) != (b"glTF", 2, len(glb)):
        raise ValueError("Invalid GLB")
    with Path("raw.glb").open("xb") as target:
        target.write(glb)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--allow-paid-cloud", action="store_true", required=True)
    parser.add_argument("images", type=Path, nargs="+")
    args = parser.parse_args(argv)
    key = os.environ.get("FAL_KEY", "").strip()
    if not key or len(args.images) not in (1, 3, 4) or Path("raw.glb").exists():
        print("Expected FAL_KEY, one or three/four views and a fresh job directory.", file=sys.stderr)
        return 2
    error = "Local cutout failed. Check the mask and isnet-general-use model. No paid request sent."
    try:
        # Suppress third-party progress, exception bodies, tokens and signed file URLs.
        with open(os.devnull, "w") as quiet, contextlib.redirect_stderr(quiet), contextlib.redirect_stdout(quiet):
            images = _cutouts(args.images)
            error = "Cloud generation or download failed. Check fal history before retrying to avoid duplicate charges."
            _generate(images, key)
    except Exception:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
