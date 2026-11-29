"""Generate distinct still-image keyframes for selected recap scenes.

Keyframes are ordinary image assets. This module deliberately does not require
an animation model, interpolation weights, or a video encoder.
"""
from __future__ import annotations

from pathlib import Path

from anime_recap.images.comfyui import ComfyUIClient
from anime_recap.images.generation import generate_scene_images
from anime_recap.images.prompts import DEFAULT_STYLE
from anime_recap.models import RecapProject, Scene


def generate_scene_keyframes(
    project: RecapProject,
    workflow: dict,
    client: ComfyUIClient,
    output_dir: str | Path,
    prompt_node_id: str,
    negative_prompt_node_id: str | None = None,
    seed_node_id: str | None = None,
    seed: int = 1,
    timeout: float = 600.0,
    style: str = DEFAULT_STYLE,
    reference_node_map: dict[str, str] | None = None,
) -> list[Path]:
    """Generate 2–4 intentionally distinct images for each selected scene.

    Add keyframe_prompts to a scene in the plan JSON. Each prompt should
    describe a visible pose/expression/action change while preserving the
    character and setting. Scenes without keyframe prompts are skipped.
    """
    project.validate()
    selected = [scene for scene in project.scenes if scene.keyframe_prompts]
    if not selected:
        raise ValueError("No scenes contain keyframe_prompts (each selected scene needs 2–4 prompts)")

    destination = Path(output_dir)
    outputs: list[Path] = []
    for scene in selected:
        scene_dir = destination / scene.scene_id
        for frame_index, prompt in enumerate(scene.keyframe_prompts, start=1):
            frame_scene = Scene(
                scene_id=scene.scene_id,
                narration=scene.narration,
                visual_prompt=prompt,
                character_ids=list(scene.character_ids),
                duration_seconds=scene.duration_seconds,
            )
            frame_project = RecapProject(
                title=project.title,
                language=project.language,
                aspect_ratio=project.aspect_ratio,
                target_width=project.target_width,
                target_height=project.target_height,
                scenes=[frame_scene],
                characters=project.characters,
            )
            generated = generate_scene_images(
                frame_project,
                workflow,
                client,
                scene_dir,
                prompt_node_id=prompt_node_id,
                negative_prompt_node_id=negative_prompt_node_id,
                seed_node_id=seed_node_id,
                seed=seed + frame_index - 1,
                timeout=timeout,
                style=style,
                reference_node_map=reference_node_map,
            )
            source = generated[0]
            target = scene_dir / f"frame_{frame_index:02d}{source.suffix.lower()}"
            if source != target:
                source.replace(target)
            outputs.append(target)
    return outputs
