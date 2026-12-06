import json

import pytest

from tools import ltx_runner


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


def test_cost_estimate_for_default_five_second_clip():
    assert ltx_runner.estimate_cost("ltx-2-3-fast", "1280x720", 5, 2) == 0.3


def test_image_data_uri_uses_correct_mime_and_base64(tmp_path):
    image = tmp_path / "scene.png"
    image.write_bytes(b"png-bytes")
    value = ltx_runner.image_data_uri(image)
    assert value.startswith("data:image/png;base64,")
    assert value.endswith("cG5nLWJ5dGVz")


def test_image_data_uri_rejects_unknown_mime(tmp_path):
    image = tmp_path / "scene.gif"
    image.write_bytes(b"gif-bytes")
    with pytest.raises(ValueError, match="Unsupported image type"):
        ltx_runner.image_data_uri(image)


def test_default_run_is_dry_run_and_never_calls_api(tmp_path, monkeypatch, capsys):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"image-bytes")
    monkeypatch.setattr(
        ltx_runner, "request_json",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not call API")),
    )
    completed, failed = ltx_runner.run_project(
        make_project(), images, tmp_path / "videos", None,
        "ltx-2-3-fast", "1280x720", 5, False, None,
    )
    assert (completed, failed) == (0, 0)
    assert "DRY RUN ONLY" in capsys.readouterr().out


def test_paid_run_requires_cost_ceiling(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"image-bytes")
    with pytest.raises(ValueError, match="max-cost-usd"):
        ltx_runner.run_project(
            make_project(), images, tmp_path / "videos", "not-used",
            "ltx-2-3-fast", "1280x720", 5, True, None,
        )


def test_paid_run_enforces_cost_ceiling_before_api(tmp_path, monkeypatch):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"image-bytes")
    monkeypatch.setattr(
        ltx_runner, "request_json",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not call API")),
    )
    with pytest.raises(ValueError, match="exceeds your ceiling"):
        ltx_runner.run_project(
            make_project(), images, tmp_path / "videos", "not-used",
            "ltx-2-3-fast", "1280x720", 5, True, 0.01,
        )


def test_paid_run_calls_provider_and_writes_report(tmp_path, monkeypatch):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"image-bytes")
    output = tmp_path / "videos"
    calls = []

    def fake_submit(api_key, image, prompt, model, resolution, duration,
                    poll_interval, max_polls, scene_id, target):
        calls.append((api_key, image.name, prompt, model, resolution, duration))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"mp4-data")

    monkeypatch.setattr(ltx_runner, "submit_and_wait", fake_submit)
    completed, failed = ltx_runner.run_project(
        make_project(), images, output, "secret-not-logged",
        "ltx-2-3-fast", "1280x720", 5, True, 0.15,
    )
    assert (completed, failed) == (1, 0)
    assert calls == [(
        "secret-not-logged", "scene_001.png", "slow camera push-in",
        "ltx-2-3-fast", "1280x720", 5,
    )]
    report = json.loads((output / "ltx_generation_report.json").read_text())
    assert report["estimated_cost_usd"] == 0.15
    assert "secret-not-logged" not in json.dumps(report)
