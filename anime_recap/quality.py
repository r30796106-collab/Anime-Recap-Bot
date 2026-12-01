"""Pillow-backed integrity and resolution checks for recap scene assets."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from anime_recap.models import RecapProject

SUPPORTED_FORMATS = {"JPEG", "PNG", "WEBP"}
DEFAULT_MIN_DIMENSION = 512
DEFAULT_MAX_PIXELS = 40_000_000
DEFAULT_NEAR_DUPLICATE_THRESHOLD = 4.0
THUMBNAIL_SIZE = (64, 64)


def _file_sha256(path: Path) -> str:
    """Hash an image incrementally so duplicate detection does not load it all."""
    digest = hashlib.sha256()
    with path.open("rb") as image_file:
        for chunk in iter(lambda: image_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _thumbnail_distance(first: bytes, second: bytes) -> float:
    """Return mean absolute RGB channel difference for two equal-size thumbnails."""
    return sum(abs(left - right) for left, right in zip(first, second)) / len(first)


def validate_recap_assets(
    project: RecapProject,
    image_paths: list[str | Path],
    *,
    min_dimension: int = DEFAULT_MIN_DIMENSION,
    max_pixels: int = DEFAULT_MAX_PIXELS,
) -> dict[str, Any]:
    """Validate scene count, prompt presence, image decoding and safe dimensions.

    Pillow is an optional runtime dependency. Install it with
    `pip install 'anime-recap-bot[quality]'` to enable decoded-image checks.
    The limits reject tiny thumbnails and unusually large images before pixel
    data is fully decoded; they do not assess artistic quality or identity.
    Byte-identical valid images are reported as non-fatal warnings because a
    still-image recap may intentionally reuse a frame. A conservative 64x64 RGB
    thumbnail comparison also warns when different files have a mean absolute
    channel difference of 4.0 or less. This coarse heuristic does not assess
    story relevance, aesthetics, or character identity.
    """
    project.validate()
    if min_dimension <= 0:
        raise ValueError("Minimum image dimension must be positive")
    if max_pixels <= 0:
        raise ValueError("Maximum image pixel count must be positive")

    issues: list[str] = []
    warnings: list[str] = []
    image_details: list[dict[str, Any]] = []
    seen_digests: dict[str, int] = {}
    seen_thumbnails: list[tuple[int, bytes]] = []
    if len(image_paths) != len(project.scenes):
        issues.append("image_count_mismatch")

    try:
        from PIL import Image
    except ImportError:
        Image = None

    for index, path_value in enumerate(image_paths):
        path = Path(path_value)
        if not path.is_file():
            issues.append(f"missing_image:{index}")
            continue
        if path.stat().st_size == 0:
            issues.append(f"empty_image:{index}")
            continue
        if Image is None:
            issues.append(f"image_decoder_unavailable:{index}")
            continue

        try:
            with Image.open(path) as image:
                image_format = image.format
                width, height = image.size
                if image_format not in SUPPORTED_FORMATS:
                    issues.append(f"unsupported_image_format:{index}")
                    continue
                if width < min_dimension or height < min_dimension:
                    issues.append(f"image_dimensions_too_small:{index}:{width}x{height}")
                    continue
                if width * height > max_pixels:
                    issues.append(f"image_dimensions_too_large:{index}:{width}x{height}")
                    continue
                image.verify()

            # Reopen after verify() and force a full decode to catch truncated
            # pixel data, not just a recognizable file header.
            with Image.open(path) as decoded:
                decoded.load()
                thumbnail = decoded.convert("RGB").resize(
                    THUMBNAIL_SIZE, Image.Resampling.LANCZOS
                ).tobytes()
            digest = _file_sha256(path)
            first_index = seen_digests.get(digest)
            if first_index is not None:
                warnings.append(f"duplicate_image_content:{index}:matches:{first_index}")
            else:
                seen_digests[digest] = index
                if seen_thumbnails:
                    distance, matching_index = min(
                        (
                            _thumbnail_distance(thumbnail, prior_thumbnail),
                            prior_index,
                        )
                        for prior_index, prior_thumbnail in seen_thumbnails
                    )
                    if distance <= DEFAULT_NEAR_DUPLICATE_THRESHOLD:
                        warnings.append(
                            f"near_duplicate_image_content:{index}:matches:"
                            f"{matching_index}:mae:{distance:.2f}"
                        )
            seen_thumbnails.append((index, thumbnail))
            image_details.append(
                {
                    "index": index,
                    "format": image_format,
                    "width": width,
                    "height": height,
                }
            )
        except (Image.DecompressionBombError, OSError, ValueError, SyntaxError, RuntimeError):
            issues.append(f"image_decode_failed:{index}")

    missing_prompts = [
        scene.scene_id for scene in project.scenes if not scene.visual_prompt.strip()
    ]
    if missing_prompts:
        issues.append("missing_visual_prompts:" + ",".join(missing_prompts))

    return {
        "ok": not issues,
        "scene_count": len(project.scenes),
        "image_count": len(image_paths),
        "image_details": image_details,
        "issues": issues,
        "warnings": warnings,
    }
