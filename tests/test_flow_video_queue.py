import json

import pytest

from tools.generation_manager import load_project
from tools.flow_video_queue import prepare_flow_video_queue


def make_project():
    return {
        "title": "Flow I2V test",
        "scenes": [
            {"scene_id": "scene_001", "image_prompt": "still one", "video_prompt": "motion one"},
            {"scene_id": "scene_002", "image_prompt": "still two", "video_prompt": "motion two"},
        ],
    }


def test_flow_video_queue_pairs_each_image_with_its_scene_prompt(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"png-one")
    (images / "image_002.webp").write_bytes(b"webp-two")
    out = tmp_path / "flow-video"

    manifest_path = prepare_flow_video_queue(make_project(), images, out)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["mode"] == "image-to-video"
    assert [job["scene_id"] for job in manifest["jobs"]] == ["scene_001", "scene_002"]
    assert [job["prompt"] for job in manifest["jobs"]] == ["motion one", "motion two"]
    assert [job["expected_filename"] for job in manifest["jobs"]] == [
        "scene_001.mp4", "scene_002.mp4"
    ]
    assert (out / "input_images/scene_001.png").read_bytes() == b"png-one"
    assert (out / "input_images/scene_002.webp").read_bytes() == b"webp-two"


def test_flow_video_queue_fails_closed_when_any_image_is_missing(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"png-one")

    with pytest.raises(ValueError, match="scene_002"):
        prepare_flow_video_queue(make_project(), images, tmp_path / "flow-video")


def test_flow_video_queue_exports_csv_and_plain_text(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"one")
    (images / "scene_002.png").write_bytes(b"two")
    out = tmp_path / "flow-video"

    prepare_flow_video_queue(make_project(), images, out)

    assert (out / "flow_video_jobs.csv").is_file()
    assert (out / "flow_video_prompts.txt").read_text(encoding="utf-8") == (
        "motion one\nmotion two\n"
    )
