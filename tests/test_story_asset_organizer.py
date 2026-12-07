import json

import pytest

from tools.story_asset_organizer import organize_story


def sample_project():
    return {
        "title": "Test Story",
        "scenes": [
            {"scene_id": "scene_001"},
            {"scene_id": "scene_002"},
        ],
    }


def make_assets(tmp_path):
    images = tmp_path / "images"
    videos = tmp_path / "videos"
    images.mkdir()
    videos.mkdir()
    (images / "scene_001.png").write_bytes(b"image-one")
    (images / "image_002.webp").write_bytes(b"image-two")
    (videos / "scene_001.mp4").write_bytes(b"video-one")
    (videos / "002.mp4").write_bytes(b"video-two")
    return images, videos


def test_organize_story_copies_flat_scene_pairs_and_keeps_sources(tmp_path):
    images, videos = make_assets(tmp_path)
    destination = organize_story(
        sample_project(), images, videos, tmp_path / "out", "AnimeRecap_Story_001"
    )

    assert sorted(path.name for path in destination.iterdir()) == [
        "scene_001.mp4", "scene_001.png", "scene_002.mp4", "scene_002.webp"
    ]
    assert (images / "scene_001.png").is_file()
    assert (videos / "scene_001.mp4").is_file()


def test_organize_story_is_idempotent_for_identical_existing_files(tmp_path):
    images, videos = make_assets(tmp_path)
    first = organize_story(sample_project(), images, videos, tmp_path / "out", "story")
    second = organize_story(sample_project(), images, videos, tmp_path / "out", "story")
    assert first == second
    assert len(list(second.iterdir())) == 4


def test_organize_story_fails_before_copying_when_pair_is_missing(tmp_path):
    images, videos = make_assets(tmp_path)
    (videos / "002.mp4").unlink()

    with pytest.raises(ValueError, match="scene_002: video missing"):
        organize_story(sample_project(), images, videos, tmp_path / "out", "story")

    assert not (tmp_path / "out").exists()


def test_organize_story_refuses_to_overwrite_different_files(tmp_path):
    images, videos = make_assets(tmp_path)
    destination = tmp_path / "out" / "story"
    destination.mkdir(parents=True)
    (destination / "scene_001.png").write_bytes(b"different")

    with pytest.raises(FileExistsError, match="scene_001.png"):
        organize_story(sample_project(), images, videos, tmp_path / "out", "story")

    assert not (destination / "scene_001.mp4").exists()


def test_organize_story_rejects_path_traversal_folder_name(tmp_path):
    images, videos = make_assets(tmp_path)
    with pytest.raises(ValueError, match="plain folder name"):
        organize_story(sample_project(), images, videos, tmp_path / "out", "../outside")
