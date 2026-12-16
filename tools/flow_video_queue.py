"""Prepare a provider-neutral Google Flow image-to-video handoff queue.

No browser automation, credentials, API calls, or paid generation are performed.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

try:
    from .generation_manager import find_image, load_project, video_prompt
except ImportError:  # direct execution
    from generation_manager import find_image, load_project, video_prompt


def prepare_flow_video_queue(project: dict, images_dir: Path, output_dir: Path) -> Path:
    """Copy matched source images and export ordered I2V jobs for manual browser use."""
    jobs_dir = output_dir / "input_images"
    jobs_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    missing = []

    for index, scene in enumerate(project["scenes"], 1):
        image = find_image(images_dir, index, scene["scene_id"])
        if image is None:
            missing.append(scene["scene_id"])
            continue
        prompt = video_prompt(scene)
        target_image = jobs_dir / f"{scene['scene_id']}{image.suffix.lower()}"
        if image.resolve() != target_image.resolve():
            shutil.copy2(image, target_image)
        jobs.append({
            "index": index,
            "scene_id": scene["scene_id"],
            "input_image": f"input_images/{target_image.name}",
            "prompt": prompt,
            "expected_filename": f"{scene['scene_id']}.mp4",
        })

    if missing:
        raise ValueError("Missing source images for scenes: " + ", ".join(missing))

    payload = {
        "schema_version": "1.0",
        "provider": "google-flow",
        "mode": "image-to-video",
        "project_title": project.get("title", "untitled"),
        "instructions": (
            "For each job, upload its input_image to Google Flow Image-to-Video, "
            "submit the matching prompt, then save the result as expected_filename. "
            "This manifest is a handoff format; browser extensions may require manual "
            "image selection or a different import schema."
        ),
        "jobs": jobs,
    }
    manifest = output_dir / "flow_video_jobs.json"
    manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with (output_dir / "flow_video_jobs.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=(
            "index", "scene_id", "input_image", "expected_filename", "prompt"
        ))
        writer.writeheader()
        writer.writerows(jobs)

    (output_dir / "flow_video_prompts.txt").write_text(
        "\n".join(job["prompt"].replace("\r", " ").replace("\n", " ") for job in jobs) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Prepare a Google Flow image-to-video handoff queue (no generation is performed)"
    )
    parser.add_argument("project_json", type=Path)
    parser.add_argument("--images", type=Path, default=Path("outputs/images"))
    parser.add_argument("--out", type=Path, default=Path("work/flow-video"))
    parser.add_argument("--share-to", type=Path)
    args = parser.parse_args(argv)
    try:
        project = load_project(args.project_json)
        manifest = prepare_flow_video_queue(project, args.images, args.out)
        if args.share_to:
            args.share_to.mkdir(parents=True, exist_ok=True)
            for name in ("flow_video_jobs.json", "flow_video_jobs.csv", "flow_video_prompts.txt"):
                shutil.copy2(args.out / name, args.share_to / name)
            if (args.out / "input_images").exists():
                target = args.share_to / "input_images"
                target.mkdir(parents=True, exist_ok=True)
                for image in (args.out / "input_images").iterdir():
                    if image.is_file():
                        shutil.copy2(image, target / image.name)
        print(f"Google Flow image-to-video handoff ready: {manifest}")
        print(f"Matched scenes: {len(project['scenes'])}")
        if args.share_to:
            print(f"Shared handoff folder: {args.share_to}")
        print("No provider request was sent; generate videos manually in the signed-in browser.")
    except (OSError, TypeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
