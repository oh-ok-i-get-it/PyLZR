"""Shows: what plays fixtures over time (docs/design/d3-scenes.md).

Pure like pylzr.fixtures: no Qt and no other app layer, so it is tested
with plain data and can run on any thread that owns it
(tests/test_architecture.py checks this).

  player   the scene player: cues choose scenes, frame() is DMX's frame source
"""

from .player import Prepared, ScenePlayer, blend, prepare_scene, render_look

__all__ = ['Prepared', 'ScenePlayer', 'blend', 'prepare_scene', 'render_look']
