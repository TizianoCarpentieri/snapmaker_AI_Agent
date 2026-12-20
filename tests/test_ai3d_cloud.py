import base64
from io import BytesIO
import json
import os
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

from PIL import Image
import pytest
import requests

from u1tools import ai3d_cloud as cloud


@pytest.fixture
def worker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FAL_KEY", "fake-secret")
    for key in ("U2NET_HOME", "REMBG_HOME"):
        monkeypatch.setenv(key, "unused")
    monkeypatch.setattr(cloud.time, "sleep", lambda _: None)
    monkeypatch.setitem(sys.modules, "rembg", None)
    calls = []

    def offline(method, url, **kwargs):
        calls.append((method, url, kwargs))
        raise AssertionError("Unexpected network call")

    monkeypatch.setattr(requests, "request", offline)
    return calls


def _image(path, color=(200, 30, 50, 0)):
    rgba = Image.new("RGBA", (40, 40), color)
    rgba.paste((50, 60, 70, 255), (10, 10, 30, 30))
    rgba.save(path)


def test_no_paid_request_without_explicit_opt_in_or_key(worker, monkeypatch):
    _image("front.png")
    for flag in ([], ["--allow-paid"]):
        with pytest.raises(SystemExit):
            cloud.main([*flag, "front.png"])
    assert cloud.main(["--allow-paid-cloud", "front.png", "front.png"]) == 2
    monkeypatch.delenv("FAL_KEY")
    assert cloud.main(["--allow-paid-cloud", "front.png"]) == 2
    assert not worker


def test_empty_mask_or_incomplete_views_never_uploaded(worker):
    _image("front.png")
    Image.new("RGBA", (40, 40)).save("empty.png")
    assert cloud.main(["--allow-paid-cloud", "front.png", "front.png", "empty.png"]) == 1
    assert not worker


def test_opaque_photo_matted_on_cpu_and_session_reused(worker, monkeypatch):
    models = []

    def new_session(model, providers):
        models.append((model, providers))
        return "session"

    def remove(image, *, session, only_mask):
        assert session == "session" and only_mask and image.mode == "RGB"
        mask = Image.new("L", image.size)
        mask.paste(255, (5, 5, 30, 30))
        return mask

    monkeypatch.setitem(sys.modules, "rembg", SimpleNamespace(new_session=new_session, remove=remove))
    _image("front.png", (1, 2, 3, 255))
    assert len(cloud._cutouts([Path("front.png")] * 3)) == 3
    assert models == [("isnet-general-use", ["CPUExecutionProvider"])]
    assert Path(os.environ["U2NET_HOME"]) == Path(sys.prefix) / "rembg"
    monkeypatch.setitem(sys.modules, "rembg", SimpleNamespace(
        new_session=new_session, remove=lambda *a, **k: Image.new("L", (40, 40), 255),
    ))
    assert cloud.main(["--allow-paid-cloud", "front.png"]) == 1
    assert not worker


class _Response:
    def __init__(self, value):
        self.data = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.status_code = 200
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def iter_content(self, chunk_size):
        yield self.data


@pytest.mark.parametrize("count", [1, 3, 4])
def test_one_shape_only_post_and_private_download(worker, monkeypatch, count):
    names = ["front.png", "right.png", "back.png", "left.png"][:count]
    for name in names:
        _image(name)
    queue_url = "https://queue.fal.run/fal-ai/meshy/requests/123"
    cdn = "https://v3b.fal.media/files/123.glb"
    glb = struct.pack("<4sII", b"glTF", 2, 20) + bytes(8)
    replies = iter([
        {"status_url": queue_url + "/status", "response_url": queue_url},
        {"status": "IN_QUEUE"}, {"status": "IN_PROGRESS"}, {"status": "COMPLETED"},
        {"model_glb": {"url": cdn}}, glb,
    ])

    def fake_request(method, url, **kwargs):
        worker.append((method, url, kwargs))
        return _Response(next(replies))

    monkeypatch.setattr(requests, "request", fake_request)
    assert cloud.main(["--allow-paid-cloud", *names]) == 0
    assert [r[0] for r in worker] == ["POST"] + ["GET"] * 5
    _, url, options = worker[0]
    assert url == cloud.QUEUE + ("image-to-3d" if count == 1 else "multi-image-to-3d")
    assert options["headers"]["X-Fal-No-Retry"] == "1"
    assert options["headers"]["X-Fal-Store-IO"] == "0"
    assert all(c[2]["allow_redirects"] is False and c[2]["timeout"] for c in worker)
    payload = options["json"].copy()
    images = [payload.pop("image_url")] if count == 1 else payload.pop("image_urls")
    assert payload == {"should_texture": False, "enable_pbr": False, "should_remesh": False}
    assert len(images) == count
    image = Image.open(BytesIO(base64.b64decode(images[0].split(",")[1])))
    assert image.getpixel((0, 0)) == (0, 0, 0, 0)
    assert image.getpixel((15, 15)) == (50, 60, 70, 255)
    assert worker[-1][1] == cdn and "headers" not in worker[-1][2]
    assert Path("raw.glb").read_bytes() == glb
    assert cloud.main(["--allow-paid-cloud", *names]) == 2
    assert len(worker) == 6


def test_timeout_never_resubmits_or_logs_secrets(worker, monkeypatch, capsys):
    _image("front.png")

    def fail(*args, **kwargs):
        worker.append(args)
        print("https://cdn.invalid/secret", file=sys.stderr)
        raise requests.Timeout("fake-secret")

    monkeypatch.setattr(requests, "request", fail)
    assert cloud.main(["--allow-paid-cloud", "front.png"]) == 1
    captured = capsys.readouterr()
    assert not captured.out and "secret" not in captured.err and "https" not in captured.err
    assert len(worker) == 1 and not Path("raw.glb").exists()


def test_untrusted_queue_cannot_receive_key(worker, monkeypatch):
    _image("front.png")

    def fake_request(method, url, **kwargs):
        worker.append(url)
        return _Response({"status_url": "https://queue.fal.run.evil.test/status"})

    monkeypatch.setattr(requests, "request", fake_request)
    assert cloud.main(["--allow-paid-cloud", "front.png"]) == 1
    assert worker == [cloud.QUEUE + "image-to-3d"]


@pytest.mark.parametrize("url,body,expected_calls", [
    ("https://fal.media.invalid/asset.glb", b"", 3),
    ("https://invalid.test\\.fal.media/asset.glb", b"", 3),
    ("https://v3.fal.media/bad.glb", b"glTF", 4),
    ("https://v3.fal.media/huge.glb", bytes(65), 4),
])
def test_reject_foreign_host_or_bad_model(worker, monkeypatch, url, body, expected_calls):
    _image("front.png")
    queue_url = "https://queue.fal.run/fal-ai/meshy/requests/123"
    replies = iter([
        {"status_url": queue_url + "/status", "response_url": queue_url},
        {"status": "COMPLETED"}, {"model_glb": {"url": url}}, body,
    ])

    def fake_request(method, target, **kwargs):
        worker.append(target)
        return _Response(next(replies))

    monkeypatch.setattr(requests, "request", fake_request)
    monkeypatch.setattr(cloud, "MAX_GLB", 64)
    assert cloud.main(["--allow-paid-cloud", "front.png"]) == 1
    assert len(worker) == expected_calls
    assert not Path("raw.glb").exists()
