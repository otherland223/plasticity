"""Scene library: `from plasticity.vlib import *` in a scene file gives you Manim plus these helpers.

Call `configure(stages=[...], stages_long=[...], voice=...)` once at the top of the scene file.
Every narrated line is appended to script.jsonl in the project directory.
"""

from manim import *  # noqa: F403

from .base import Base  # noqa: F401
from .helpers import *  # noqa: F403
from .settings import configure, settings  # noqa: F401
from .spoken import SPOKEN, speakable  # noqa: F401
from .tts import tts  # noqa: F401
