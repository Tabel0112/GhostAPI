import os
from unittest.mock import patch

from Agents.browser_worker.config import Settings


def test_local_browser_default_and_explicit_steel_override():
    with patch.dict(os.environ, clear=True):
        assert Settings().browser == "local"
        assert Settings.from_env().browser == "local"

        os.environ["WORKER_BROWSER"] = "steel"
        assert Settings.from_env().browser == "steel"
