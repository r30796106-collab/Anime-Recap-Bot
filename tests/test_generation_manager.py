import json

import pytest

from tools.generation_manager import load_project, prepare_images, prepare_videos, status


def project_file(tmp_path):
    path = tmp_path / "project.json"
    path.write_text(json.dumps({
        "title": "Test",
        "scenes": [
            {"scene_id": "scene_001", "image_prompt": "image one", "video_prompt": "motion one"},
            {"scene_id": "scene_002", "visual_prompt": "image two", "video_prompt": "motion two"},
        ],
    }), encoding="utf-8")
    return path


def test_prepare_images_writes_ordered_prompts_and_manifest(tmp_path):
    project = load_project(project_file(tmp_path))
    out = tmp_path / "flow"
    prompt_file = prepare_images(project, out)
    assert prompt_file.read_text(encoding="utf-8") == "image one\nimage two\n"
    manifest = json.loads((out / "flow_manifest.json").read_text(encoding="utf-8"))
    assert [job["scene_id"] for job in manifest["jobs"]] == ["scene_001", "scene_002"]


def test_prepare_videos_maps_images_to_scene_prompts(tmp_path):
    project = load_project(project_file(tmp_path))
    images = tmp_path / "images"
    images.mkdir()
    (images / "image_001.png").write_bytes(b"image")
    (images / "scene_002.webp").write_bytes(b"image")
    result = prepare_videos(project, images, tmp_path / "meta")
    manifest = json.loads(result.read_text(encoding="utf-8"))
    assert [job["prompt"] for job in manifest["jobs"]] == ["motion one", "motion two"]
    assert [job["scene_id"] for job in manifest["jobs"]] == ["scene_001", "scene_002"]


def test_prepare_videos_fails_when_any_scene_image_is_missing(tmp_path):
    project = load_project(project_file(tmp_path))
    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"image")
    with pytest.raises(ValueError, match="scene_002"):
        prepare_videos(project, images, tmp_path / "meta")


def test_status_reports_missing_assets(tmp_path):
    project = load_project(project_file(tmp_path))
    assert status(project, tmp_path / "images", tmp_path / "videos") == 1


def test_load_project_rejects_duplicate_scene_ids(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"scenes": [
        {"scene_id": "same"}, {"scene_id": "same"}
    ]}), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        load_project(path)


def test_prepare_images_cli_copies_prompt_file_to_shared_storage(tmp_path):
    from tools.generation_manager import main

    project = project_file(tmp_path)
    output = tmp_path / "flow"
    shared = tmp_path / "shared" / "AnimeRecap"
    result = main([
        "prepare-images", str(project),
        "--out", str(output),
        "--share-to", str(shared),
    ])
    assert result == 0
    assert (shared / "flow_prompts.txt").read_text(encoding="utf-8") == (
        output / "flow_prompts.txt"
    ).read_text(encoding="utf-8")


def test_load_project_rejects_empty_scenes(tmp_path):
    path = tmp_path / "empty.json"
    path.write_text(json.dumps({"scenes": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="at least one"):
        load_project(path)


def test_load_project_rejects_path_like_scene_ids(tmp_path):
    path = tmp_path / "unsafe.json"
    path.write_text(json.dumps({
        "scenes": [{"scene_id": "../outside", "image_prompt": "image", "video_prompt": "motion"}]
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid scene_id"):
        load_project(path)


def test_prepare_images_rejects_blank_prompt(tmp_path):
    project = {
        "scenes": [{"scene_id": "scene_001", "image_prompt": "   "}]
    }
    with pytest.raises(ValueError, match="scene_001"):
        prepare_images(project, tmp_path / "flow")


def test_find_image_supports_existing_cli_filename_convention(tmp_path):
    from tools.generation_manager import find_image

    images = tmp_path / "images"
    images.mkdir()
    expected = images / "001_scene_001.webp"
    expected.write_bytes(b"image")
    assert find_image(images, 1, "scene_001") == expected


def test_find_image_ignores_zero_byte_files(tmp_path):
    from tools.generation_manager import find_image

    images = tmp_path / "images"
    images.mkdir()
    (images / "scene_001.png").write_bytes(b"")
    assert find_image(images, 1, "scene_001") is None


def test_prepare_images_flattens_multiline_prompts_to_one_queue_line(tmp_path):
    project = {
        "scenes": [
            {"scene_id": "scene_001", "image_prompt": "first line\\nsecond line"}
        ]
    }
    prompt_file = prepare_images(project, tmp_path / "flow")
    assert prompt_file.read_text(encoding="utf-8") == "first line second line\\n"
