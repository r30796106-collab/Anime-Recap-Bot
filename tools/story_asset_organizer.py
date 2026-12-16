"""Collect matching scene images and videos into one flat story folder.

Copies assets (never moves or deletes originals) and refuses incomplete or
conflicting collections so a partial run cannot silently overwrite files.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

try:
    from .generation_manager import find_image, load_project
except ImportError:  # direct execution from the repository root
    from generation_manager import find_image, load_project

VIDEO_EXTENSIONS = (".mp4", ".webm")


def find_video(videos_dir: Path, index: int, scene_id: str) -> Path | None:
    candidates = []
    for ext in VIDEO_EXTENSIONS:
        candidates.extend((
            videos_dir / f"{scene_id}{ext}",
            videos_dir / f"{index:03d}_{scene_id}{ext}",
            videos_dir / f"video_{index:03d}{ext}",
            videos_dir / f"{index:03d}{ext}",
        ))
    matches = [path for path in candidates if path.is_file() and path.stat().st_size > 0]
    if len(matches) > 1:
        raise ValueError(
            f"Multiple video files match {scene_id}: " + ", ".join(path.name for path in matches)
        )
    return matches[0] if matches else None


def organize_story(
    project: dict,
    images_dir: Path,
    videos_dir: Path,
    output_root: Path,
    story_name: str,
) -> Path:
    """Copy every scene's image/video pair into output_root/story_name."""
    if not story_name or story_name in {".", ".."} or any(
        char in story_name for char in ("/", "\\", "\\0")
    ):
        raise ValueError("story_name must be a plain folder name")

    pairs = []
    missing = []
    for index, scene in enumerate(project["scenes"], 1):
        scene_id = scene["scene_id"]
        image = find_image(images_dir, index, scene_id)
        video = find_video(videos_dir, index, scene_id)
        if image is None:
            missing.append(f"{scene_id}: image missing")
        if video is None:
            missing.append(f"{scene_id}: video missing")
        if image is not None and video is not None:
            pairs.append((scene_id, image, video))

    if missing:
        raise ValueError("Story collection incomplete; no files copied. " + "; ".join(missing))

    destination = output_root / story_name
    planned = []
    for scene_id, image, video in pairs:
        planned.extend((
            (image, destination / f"{scene_id}{image.suffix.lower()}"),
            (video, destination / f"{scene_id}{video.suffix.lower()}"),
        ))

    conflicts = []
    for source, target in planned:
        if target.exists() and (
            not target.is_file()
            or (not target.samefile(source) and not _same_file_bytes(source, target))
        ):
            conflicts.append(target.name)
    if conflicts:
        raise FileExistsError(
            "Destination contains different files; nothing copied: " + ", ".join(conflicts)
        )

    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    for source, target in planned:
        if target.exists():
            print(f"SKIP identical: {target.name}")
            continue
        shutil.copy2(source, target)
        copied += 1

    print(f"Story folder: {destination}")
    print(f"Scene pairs: {len(pairs)}; files copied: {copied}; existing identical files skipped")
    return destination


def _same_file_bytes(source: Path, target: Path) -> bool:
    if source.stat().st_size != target.stat().st_size:
        return False
    with source.open("rb") as left, target.open("rb") as right:
        while True:
            a = left.read(1024 * 1024)
            b = right.read(1024 * 1024)
            if a != b:
                return False
            if not a:
                return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Copy matched scene images and MP4s into one flat story folder"
    )
    parser.add_argument("project_json", type=Path)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--videos", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("outputs/stories"))
    parser.add_argument("--story-name", help="Folder name; defaults to AnimeRecap_<project title>")
    args = parser.parse_args(argv)

    try:
        project = load_project(args.project_json)
        title = str(project.get("title") or "Story")
        default_name = "AnimeRecap_" + "_".join(title.split())
        story_name = args.story_name or default_name
        organize_story(project, args.images, args.videos, args.out, story_name)
    except (OSError, TypeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
