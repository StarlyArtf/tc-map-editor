"""Paths for optional local integration tests. Never store a developer's install path."""
import os
from pathlib import Path
from tclevel.game_assets import installed_game_directories

GAME = (Path(os.environ['TC_TEST_GAME']) if os.environ.get('TC_TEST_GAME') else
        next((p for p in installed_game_directories() if (p/'campaign/main/meta.txt').is_file()),
             Path('missing-game')))
