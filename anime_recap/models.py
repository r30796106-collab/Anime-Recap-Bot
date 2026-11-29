"""Small, provider-neutral data models used across pipeline stages."""
from dataclasses import dataclass, field


@dataclass(slots=True)
class Character:
    character_id: str
    name: str
    visual_description: str
    reference_image: str | None = None
    negative_prompt: str = ""

    def validate(self) -> None:
        if not self.character_id.strip() or not self.name.strip():
            raise ValueError("Character ID and name must not be empty")
        if not self.visual_description.strip():
            raise ValueError(f"Character {self.character_id} needs a visual description")


@dataclass(slots=True)
class Scene:
    scene_id: str
    narration: str
    visual_prompt: str = ""
    character_ids: list[str] = field(default_factory=list)
    duration_seconds: float = 4.0
    keyframe_prompts: list[str] = field(default_factory=list)


@dataclass(slots=True)
class RecapProject:
    title: str
    language: str = "hi"
    aspect_ratio: str = "9:16"
    target_width: int = 1080
    target_height: int = 1920
    scenes: list[Scene] = field(default_factory=list)
    characters: list[Character] = field(default_factory=list)

    def validate(self) -> None:
        if not self.title.strip():
            raise ValueError("Project title must not be empty")
        if self.aspect_ratio != "9:16":
            raise ValueError("V1 currently supports vertical 9:16 output only")
        if self.target_width <= 0 or self.target_height <= 0:
            raise ValueError("Output dimensions must be positive")
        if any(scene.duration_seconds <= 0 for scene in self.scenes):
            raise ValueError("Every scene duration must be positive")
        for scene in self.scenes:
            if scene.keyframe_prompts:
                if not 2 <= len(scene.keyframe_prompts) <= 4:
                    raise ValueError("Selected motion scenes need 2 to 4 keyframe prompts")
                if any(not isinstance(prompt, str) or not prompt.strip() for prompt in scene.keyframe_prompts):
                    raise ValueError("Keyframe prompts must be non-empty strings")
        character_ids = [character.character_id for character in self.characters]
        if len(character_ids) != len(set(character_ids)):
            raise ValueError("Character IDs must be unique")
        for character in self.characters:
            character.validate()
        if self.characters:
            known_ids = set(character_ids)
            for scene in self.scenes:
                unknown = set(scene.character_ids) - known_ids
                if unknown:
                    raise ValueError(
                        f"Scene {scene.scene_id} references unknown characters: {sorted(unknown)}"
                    )
