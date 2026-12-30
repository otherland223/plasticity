"""Per-video settings, shared by the scene base class, the helpers and the voice."""

from dataclasses import dataclass, field


@dataclass
class Settings:
    stages: list[str] = field(default_factory=list)  # short names on the progress strip
    stages_long: list[str] = field(default_factory=list)  # titles in the stage header
    strip: bool = True  # show the progress strip; the map of the player shows the same and more
    voice: str = "am_michael"
    speed: float = 1.0
    hold: float = 0.35  # extra seconds before the next line, on top of the caption fades


settings = Settings()


def configure(stages=None, stages_long=None, voice=None, speed=None, hold=None, strip=None):
    """Change only the settings that are given."""
    given = {"stages": stages, "stages_long": stages_long, "voice": voice, "speed": speed, "hold": hold,
             "strip": strip}
    for name, value in given.items():
        if value is not None:
            setattr(settings, name, value)
