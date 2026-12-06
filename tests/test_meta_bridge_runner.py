import json

from tools import meta_bridge_runner as runner


def make_project():
    return {
        "title": "Test Story",
        "scenes": [
            {
                "scene_id": "scene_001",
                "image_prompt": "still image",
                "video_prompt": "slow camera push-in",
            }
        ],
    }


def test_animate_project_uploads_image_and_copies_video(tmp_path, monkeypatch):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"image-bytes")
    bridge_root = tmp_path / "bridge-downloads"
    bridge_file = bridge_root / "test-story" / "scene_001-1.mp4"
    bridge_file.parent.mkdir(parents=True)
    bridge_file.write_bytes(b"video-bytes")
    output = tmp_path / "videos"

    monkeypatch.setattr(runner, "_upload_image", lambda base, path: {
        "success": True, "source_media_ent_id": "media-123"
    })
    calls = []

    def fake_request(base, endpoint, payload=None, timeout=240):
        calls.append((endpoint, payload))
        if endpoint == "/healthz":
            return {"status": "ok", "cookies": "ready"}
        return {
            "success": True,
            "download": {
                "success": True,
                "results": [{"success": True, "file_path": str(bridge_file)}],
            },
        }

    monkeypatch.setattr(runner, "_request_json", fake_request)
    completed, failed = runner.animate_project(
        make_project(), images, output, bridge_root, "http://127.0.0.1:18081"
    )

    assert (completed, failed) == (1, 0)
    assert (output / "scene_001.mp4").read_bytes() == b"video-bytes"
    assert calls[1][0] == "/image-to-video/download"
    assert calls[1][1]["source_media_ent_id"] == "media-123"
    assert calls[1][1]["prompt"] == "slow camera push-in"
    report = json.loads((output / "meta_generation_report.json").read_text())
    assert report["completed_scenes"] == 1


def test_animate_project_skips_existing_video(tmp_path, monkeypatch):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"image-bytes")
    output = tmp_path / "videos"
    output.mkdir()
    (output / "scene_001.mp4").write_bytes(b"already-done")

    monkeypatch.setattr(runner, "_upload_image", lambda *args: (_ for _ in ()).throw(
        AssertionError("existing scene should not upload again")
    ))
    monkeypatch.setattr(runner, "_request_json", lambda *args, **kwargs: {
        "status": "ok", "cookies": "ready"
    })

    completed, failed = runner.animate_project(
        make_project(), images, output, tmp_path / "bridge-downloads",
        "http://127.0.0.1:18081"
    )
    assert (completed, failed) == (1, 0)


def test_animate_project_rejects_download_outside_bridge_root(tmp_path, monkeypatch):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"image-bytes")
    outside = tmp_path / "private.txt"
    outside.write_text("do not copy")
    bridge_root = tmp_path / "bridge-downloads"

    monkeypatch.setattr(runner, "_upload_image", lambda *args: {
        "success": True, "source_media_ent_id": "media-123"
    })
    monkeypatch.setattr(runner, "_request_json", lambda base, endpoint, payload=None, timeout=240: (
        {"status": "ok", "cookies": "ready"} if endpoint == "/healthz" else {
            "download": {"results": [{"success": True, "file_path": str(outside)}]}
        }
    ))

    completed, failed = runner.animate_project(
        make_project(), images, tmp_path / "videos", bridge_root,
        "http://127.0.0.1:18081"
    )
    assert (completed, failed) == (0, 1)


def test_bridge_url_rejects_non_local_hosts():
    import pytest

    with pytest.raises(ValueError, match="localhost"):
        runner.validate_bridge_url("http://example.com:18081")


def test_bridge_url_rejects_https_and_credentials():
    import pytest

    with pytest.raises(ValueError, match="localhost"):
        runner.validate_bridge_url("https://127.0.0.1:18081")
    with pytest.raises(ValueError, match="localhost"):
        runner.validate_bridge_url("http://user:password@127.0.0.1:18081")


def test_bridge_url_accepts_loopback_addresses():
    assert runner.validate_bridge_url("http://127.0.0.1:18081/") == "http://127.0.0.1:18081"
    assert runner.validate_bridge_url("http://localhost:18081") == "http://localhost:18081"
