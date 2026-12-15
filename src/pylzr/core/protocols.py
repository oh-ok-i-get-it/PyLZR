from typing import Protocol


class NoteOutput(Protocol):
    """Anything that can play a note: MIDIOutput today, DMX later."""

    def press_note(self, note: int, *, skip_if_last: bool = False) -> None: ...
    # skip_if_last: an output that can tell (MIDI) sends nothing if `note` is the last note it sent
