from typing import Protocol

from .cues import Cue


class CueOutput(Protocol):
    """Anything cues can go to: MIDIOutput (plays a note), DMXOutput (D3's
    scene player), OutputSwitch (one of them)."""

    def send(self, cue: Cue) -> None: ...
