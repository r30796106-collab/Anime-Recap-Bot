import pytest
from PIL import Image, ImageDraw

from anime_recap.models import RecapProject, Scene
from anime_recap.quality import validate_recap_assets


def _project(scene_count=1):
    return RecapProject(
        "demo",
        scenes=[Scene(f"s{i}", "hello", "anime scene") for i in range(scene_count)],
    )


def _write_image(path, image_format="PNG", size=(512, 512)):
    Image.new("RGB", size, color=(30, 60, 90)).save(path, format=image_format)
    return path


def _write_pattern_image(path):
    image = Image.new("RGB", (512, 512), (20, 30, 40))
    draw = ImageDraw.Draw(image)
    for x in range(0, 512, 64):
        draw.rectangle((x, 0, x + 31, 511), fill=(x // 2, 50, 120))
    for y in range(0, 512, 64):
        draw.rectangle((0, y, 511, y + 15), fill=(30, y // 2, 180))
    draw.ellipse((100, 100, 180, 180), fill=(230, 180, 50))
    image.save(path)
    return path


def test_quality_preflight_reports_missing_images_and_prompts(tmp_path):
    project = RecapProject("demo", scenes=[Scene("s1", "hello")])
    report = validate_recap_assets(project, [])
    assert report["ok"] is False
    assert "image_count_mismatch" in report["issues"]
    assert any(item.startswith("missing_visual_prompts") for item in report["issues"])


@pytest.mark.parametrize("image_format", ["PNG", "JPEG", "WEBP"])
def test_quality_preflight_decodes_supported_formats(tmp_path, image_format):
    suffix = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}[image_format]
    image = _write_image(tmp_path / f"scene{suffix}", image_format=image_format)

    report = validate_recap_assets(_project(), [image])

    assert report["ok"] is True
    assert report["image_details"] == [
        {"index": 0, "format": image_format, "width": 512, "height": 512}
    ]


def test_quality_preflight_rejects_byte_identical_scene_images(tmp_path):
    first = _write_image(tmp_path / "scene-1.png")
    second = tmp_path / "scene-2.png"
    second.write_bytes(first.read_bytes())

    report = validate_recap_assets(_project(scene_count=2), [first, second])

    assert report["ok"] is True
    assert "duplicate_image_content:1:matches:0" in report["warnings"]


def test_quality_preflight_warns_for_near_duplicate_images(tmp_path):
    first = _write_pattern_image(tmp_path / "scene-1.png")
    with Image.open(first) as source:
        slightly_changed = source.copy()
    ImageDraw.Draw(slightly_changed).ellipse((250, 250, 258, 258), fill=(255, 0, 0))
    second = tmp_path / "scene-2.png"
    slightly_changed.save(second)

    report = validate_recap_assets(_project(scene_count=2), [first, second])

    assert report["ok"] is True
    assert any(
        warning.startswith("near_duplicate_image_content:1:matches:0:mae:")
        for warning in report["warnings"]
    )
    assert not any(warning.startswith("duplicate_image_content:") for warning in report["warnings"])


def test_quality_preflight_accepts_distinct_scene_images(tmp_path):
    first = _write_image(tmp_path / "scene-1.png")
    second = tmp_path / "scene-2.png"
    Image.new("RGB", (512, 512), color=(90, 60, 30)).save(second)

    report = validate_recap_assets(_project(scene_count=2), [first, second])

    assert report["ok"] is True
    assert not any(
        warning.startswith(("duplicate_image_content:", "near_duplicate_image_content:"))
        for warning in report["warnings"]
    )


def test_quality_preflight_rejects_unrecognized_image_bytes(tmp_path):
    image = tmp_path / "scene.png"
    image.write_bytes(b"not-an-image")

    report = validate_recap_assets(_project(), [image])

    assert report["ok"] is False
    assert "image_decode_failed:0" in report["issues"]


def test_quality_preflight_rejects_truncated_image_data(tmp_path):
    image = _write_image(tmp_path / "scene.png")
    image.write_bytes(image.read_bytes()[:40])

    report = validate_recap_assets(_project(), [image])

    assert report["ok"] is False
    assert "image_decode_failed:0" in report["issues"]


def test_quality_preflight_rejects_low_resolution_images(tmp_path):
    image = _write_image(tmp_path / "thumbnail.png", size=(256, 384))

    report = validate_recap_assets(_project(), [image])

    assert report["ok"] is False
    assert "image_dimensions_too_small:0:256x384" in report["issues"]


def test_quality_preflight_rejects_images_over_pixel_limit(tmp_path):
    image = _write_image(tmp_path / "large.png", size=(64, 64))

    report = validate_recap_assets(_project(), [image], min_dimension=1, max_pixels=1000)

    assert report["ok"] is False
    assert "image_dimensions_too_large:0:64x64" in report["issues"]


def test_quality_preflight_rejects_unsupported_image_format(tmp_path):
    image = _write_image(tmp_path / "scene.gif", image_format="GIF")

    report = validate_recap_assets(_project(), [image])

    assert report["ok"] is False
    assert "unsupported_image_format:0" in report["issues"]
