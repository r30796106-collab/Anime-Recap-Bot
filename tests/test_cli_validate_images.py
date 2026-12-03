import json
import sys

import pytest
from PIL import Image

from anime_recap import cli


def _write_plan(path):
    path.write_text(
        json.dumps(
            {
                "title": "Image-only sample",
                "scenes": [
                    {"scene_id": "scene_001", "narration": "पहला दृश्य", "visual_prompt": "पहला दृश्य"},
                    {"scene_id": "scene_002", "narration": "दूसरा दृश्य", "visual_prompt": "दूसरा दृश्य"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _write_image(path, color):
    Image.new("RGB", (512, 512), color=color).save(path, format="PNG")
    return path


def test_validate_images_command_checks_assets_without_video_export(
    tmp_path, monkeypatch, capsys
):
    plan = tmp_path / "plan.json"
    _write_plan(plan)
    images = tmp_path / "images"
    images.mkdir()
    _write_image(images / "001_scene_001.png", (20, 40, 60))
    _write_image(images / "scene_002.png", (180, 140, 100))

    monkeypatch.setattr(
        sys, "argv",
        ["anime-recap", "validate-images", str(plan), "--images-dir", str(images)],
    )

    cli.main()

    output = capsys.readouterr().out
    assert "Checked 2 planned scenes; 2 images decoded; 0 issues; 0 warnings" in output
    assert "All scene images passed integrity and resolution checks." in output


def test_validate_images_reports_duplicate_warning_without_failing(
    tmp_path, monkeypatch, capsys
):
    plan = tmp_path / "plan.json"
    _write_plan(plan)
    images = tmp_path / "images"
    images.mkdir()
    first = _write_image(images / "001_scene_001.png", (20, 40, 60))
    (images / "002_scene_002.png").write_bytes(first.read_bytes())

    monkeypatch.setattr(
        sys, "argv",
        ["anime-recap", "validate-images", str(plan), "--images-dir", str(images)],
    )

    cli.main()

    output = capsys.readouterr().out
    assert "WARNING: duplicate_image_content:1:matches:0" in output
    assert "0 issues; 1 warnings" in output


def test_validate_images_returns_nonzero_for_missing_scene_asset(
    tmp_path, monkeypatch, capsys
):
    plan = tmp_path / "plan.json"
    _write_plan(plan)
    images = tmp_path / "images"
    images.mkdir()
    _write_image(images / "001_scene_001.png", (20, 40, 60))

    monkeypatch.setattr(
        sys, "argv",
        ["anime-recap", "validate-images", str(plan), "--images-dir", str(images)],
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 1
    output = capsys.readouterr().out
    assert "1 images decoded; 1 issues" in output
    assert "ERROR: missing_image:1" in output
