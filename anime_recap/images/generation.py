"""ComfyUI scene-image orchestration for a user-supplied API workflow."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from anime_recap.images.comfyui import ComfyUIClient, ComfyUIError
from anime_recap.images.prompts import (
    DEFAULT_STYLE,
    build_scene_negative_prompt,
    build_scene_prompt,
)
from anime_recap.models import RecapProject


def _image_descriptors(history_record: dict[str, Any]) -> list[dict[str, str]]:
    outputs = history_record.get("outputs")
    if not isinstance(outputs, dict):
        return []
    images: list[dict[str, str]] = []
    for node_output in outputs.values():
        if not isinstance(node_output, dict):
            continue
        node_images = node_output.get("images", [])
        if not isinstance(node_images, list):
            continue
        for descriptor in node_images:
            if (
                isinstance(descriptor, dict)
                and all(
                    isinstance(descriptor.get(key), str)
                    for key in ("filename", "subfolder", "type")
                )
            ):
                images.append(descriptor)
    return images


def _prepare_reference_images(
    project: RecapProject,
    workflow: dict[str, Any],
    client: ComfyUIClient,
    reference_node_map: dict[str, str] | None,
) -> dict[str, str]:
    """Upload character references once and return their LoadImage input values."""
    used_character_ids = {
        character_id for scene in project.scenes for character_id in scene.character_ids
    }
    referenced_characters = [
        character
        for character in project.characters
        if character.character_id in used_character_ids and character.reference_image is not None
    ]
    if not referenced_characters:
        return {}
    if not isinstance(reference_node_map, dict):
        raise TypeError(
            "Character reference images require a JSON mapping from character IDs "
            "to ComfyUI LoadImage node IDs"
        )
    if not all(
        isinstance(character_id, str) and isinstance(node_id, str)
        for character_id, node_id in reference_node_map.items()
    ):
        raise TypeError("Reference node map keys and values must be strings")

    characters_by_id = {character.character_id: character for character in project.characters}
    unknown_characters = set(reference_node_map) - set(characters_by_id)
    if unknown_characters:
        raise ValueError(
            "Reference node map contains unknown character IDs: "
            + ", ".join(sorted(unknown_characters))
        )
    node_ids = list(reference_node_map.values())
    if (
        any(not isinstance(node_id, str) or not node_id.strip() for node_id in node_ids)
        or len(node_ids) != len(set(node_ids))
    ):
        raise ValueError("Reference node IDs must be non-empty and unique")

    uploaded_by_path: dict[Path, str] = {}
    reference_inputs: dict[str, str] = {}
    for character in referenced_characters:
        node_id = reference_node_map.get(character.character_id)
        if not isinstance(node_id, str) or not node_id.strip():
            raise ValueError(
                f"Character {character.character_id!r} needs a mapped ComfyUI LoadImage node"
            )
        node = workflow.get(node_id)
        if (
            not isinstance(node, dict)
            or node.get("class_type") != "LoadImage"
            or not isinstance(node.get("inputs"), dict)
            or "image" not in node["inputs"]
        ):
            raise ValueError(
                f"Reference node {node_id!r} must be a LoadImage node with an image input"
            )
        if not isinstance(character.reference_image, str) or not character.reference_image.strip():
            raise ValueError(
                f"Character {character.character_id!r} has an empty reference image path"
            )

        reference_path = Path(character.reference_image).expanduser()
        if not reference_path.is_file():
            raise FileNotFoundError(reference_path)
        resolved_path = reference_path.resolve()
        if resolved_path not in uploaded_by_path:
            uploaded = client.upload_image(resolved_path, subfolder="anime-recap")
            if not isinstance(uploaded, dict):
                raise ComfyUIError("ComfyUI returned an invalid reference image descriptor")
            name = uploaded.get("name")
            subfolder = uploaded.get("subfolder")
            upload_type = uploaded.get("type")
            if (
                not isinstance(name, str)
                or not name.strip()
                or Path(name).name != name
                or "\\" in name
                or not isinstance(subfolder, str)
                or upload_type != "input"
            ):
                raise ComfyUIError("ComfyUI returned an invalid reference image descriptor")
            if subfolder and (
                subfolder.startswith("/")
                or "\\" in subfolder
                or any(part in {"", ".", ".."} for part in subfolder.split("/"))
            ):
                raise ComfyUIError("ComfyUI returned an unsafe reference image subfolder")
            uploaded_by_path[resolved_path] = (
                f"{subfolder}/{name}" if subfolder else name
            )
        reference_inputs[character.character_id] = uploaded_by_path[resolved_path]
    return reference_inputs


def generate_scene_images(
    project: RecapProject,
    workflow: dict[str, Any],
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
    """Generate and download one ComfyUI image per scene using an API-format workflow."""
    project.validate()
    if not project.scenes:
        raise ValueError("The recap plan contains no scenes")
    if not isinstance(workflow, dict) or not workflow:
        raise ValueError("A non-empty ComfyUI API workflow is required")
    if not prompt_node_id:
        raise ValueError("A ComfyUI positive prompt node ID is required")
    if seed < 0:
        raise ValueError("Seed must not be negative")

    prompt_node = workflow.get(prompt_node_id)
    if not isinstance(prompt_node, dict) or not isinstance(prompt_node.get("inputs"), dict):
        raise TypeError(f"Positive prompt node {prompt_node_id!r} is missing or invalid")
    if "text" not in prompt_node["inputs"]:
        raise ValueError(f"Positive prompt node {prompt_node_id!r} has no text input")
    if negative_prompt_node_id:
        negative_node = workflow.get(negative_prompt_node_id)
        if not isinstance(negative_node, dict) or not isinstance(negative_node.get("inputs"), dict):
            raise ValueError(f"Negative prompt node {negative_prompt_node_id!r} is missing or invalid")
        if "text" not in negative_node["inputs"]:
            raise ValueError(f"Negative prompt node {negative_prompt_node_id!r} has no text input")
    if seed_node_id:
        seed_node = workflow.get(seed_node_id)
        if not isinstance(seed_node, dict) or not isinstance(seed_node.get("inputs"), dict):
            raise ValueError(f"Seed node {seed_node_id!r} is missing or invalid")
        if "seed" not in seed_node["inputs"]:
            raise ValueError(f"Seed node {seed_node_id!r} has no seed input")

    reference_inputs = _prepare_reference_images(
        project, workflow, client, reference_node_map
    )
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    for index, scene in enumerate(project.scenes, start=1):
        if not scene.visual_prompt.strip():
            raise ValueError(f"Scene {scene.scene_id} has no visual prompt")
        if Path(scene.scene_id).name != scene.scene_id or scene.scene_id in {".", ".."}:
            raise ValueError(f"Unsafe scene ID for output filename: {scene.scene_id!r}")
        scene_workflow = deepcopy(workflow)
        scene_workflow[prompt_node_id]["inputs"]["text"] = build_scene_prompt(
            project, scene, style=style
        )
        if negative_prompt_node_id:
            scene_workflow[negative_prompt_node_id]["inputs"]["text"] = build_scene_negative_prompt(
                project, scene
            )
        if seed_node_id:
            scene_workflow[seed_node_id]["inputs"]["seed"] = seed + index - 1
        for character_id in scene.character_ids:
            if character_id in reference_inputs:
                node_id = reference_node_map[character_id]
                scene_workflow[node_id]["inputs"]["image"] = reference_inputs[character_id]

        prompt_id = client.submit_workflow(scene_workflow)
        record = client.wait_for_completion(prompt_id, timeout=timeout)
        descriptors = _image_descriptors(record)
        if not descriptors:
            raise ComfyUIError(f"ComfyUI workflow {prompt_id} completed without image outputs")
        suffix = Path(descriptors[0]["filename"]).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            suffix = ".png"
        output_path = destination / f"{index:03d}_{scene.scene_id}{suffix}"
        generated.append(client.download_image(descriptors[0], output_path))
    return generated
