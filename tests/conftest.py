import shutil
from pathlib import Path

import pytest

from explainer.render.stitch import render

EXAMPLE = Path(__file__).parents[1] / "examples" / "binary_search"


@pytest.fixture(scope="session")
def result(tmp_path_factory):
    """The two-scene example, rendered once for all tests."""
    project = tmp_path_factory.mktemp("binary search")  # the space checks path quoting
    shutil.copy(EXAMPLE / "video.py", project)
    shutil.copytree(EXAMPLE / "review", project / "review")
    return render(project / "video.py", quality="l", tts="stub")
