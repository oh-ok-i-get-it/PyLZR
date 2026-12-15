from bisect import bisect_right
from collections.abc import Sequence
from ..core.app_logger import Tone, get_logger
from ..core.cues import ModeCue
from ..core.protocols import CueOutput

log = get_logger('soundmode')


class SoundMode:
    """Maps windowed frequency averages to cues via a 4x4 mode matrix.

    Maintains two independent threshold axes ('low' and 'high' band), each
    with three cutoff levels that divide the energy range into four modes
    (0-3). The (low_mode, high_mode) pair, with dual mode, makes a ModeCue,
    which is sent through the injected CueOutput (the MIDI output turns it
    into a note; core/cues.py).

    `enabled` is the app's Sound Mode switch: while it is off, callers skip
    check_mode() and the keyboard sends cues instead.
    """

    def __init__(
        self,
        low_thresholds:  Sequence[float],   # (quiet, mode 1, mode 2) cutoffs
        high_thresholds: Sequence[float],
        output: CueOutput,
        dm_toggle_rate: int = 120,
    ):
        self._output = output
        self.enabled = False

        self.low_mode  = -1
        self.high_mode = -1

        self.dm_on         = True
        self.dm_mode_label = 1

        self._thresholds = {'low': list(low_thresholds), 'high': list(high_thresholds)}

        self._dm_count       = 0
        self._dm_toggle_rate = dm_toggle_rate

    def set_mode(self, low_avg: float, high_avg: float):
        self.low_mode  = bisect_right(self._thresholds['low'],  low_avg)
        self.high_mode = bisect_right(self._thresholds['high'], high_avg)

    def update_mode(self):
        lm, hm = self.low_mode, self.high_mode
        cue = ModeCue(lm, hm, dual=self.dm_on and (lm, hm) != (0, 0))     # the quiet cue is never dual
        self.dm_mode_label = 2 if cue.dual else 1
        self._output.send(cue)
        # Q31: the note is the MIDI output's business (it logs it at DEBUG)
        log.info(f'SoundMode: LOW={lm} HIGH={hm} | DualMode={self.dm_mode_label}', extra={'tone': Tone.MODE})

    def reset(self):
        """Forget the last mode so the next check_mode() sends a note even if
        the mode is unchanged (e.g. after manual keyboard cues)."""
        self.low_mode  = -1
        self.high_mode = -1

    def check_mode(self, low_avg: float, high_avg: float):
        prev = (self.low_mode, self.high_mode)
        self.set_mode(low_avg, high_avg)
        if (self.low_mode, self.high_mode) != prev:
            self.update_mode()

    def go_quiet(self) -> bool:
        """The quiet cue (LOW 0 / HIGH 0, which MIDI plays as SPACE), as if
        the music had stopped, unless that is already the mode. For when audio
        stops arriving (docs/design/safety-phase.md Q15). Callers check `enabled`,
        as for check_mode(). Returns True if the cue was issued (a MIDI port
        whose last note is already SPACE skips it, Q21)."""
        if (self.low_mode, self.high_mode) == (0, 0):
            return False
        self.low_mode = self.high_mode = 0
        self.update_mode()
        return True

    def advance_dm_counter(self):
        self._dm_count += 1
        if self._dm_count >= self._dm_toggle_rate:
            self.toggle_dm_mode()
            self._dm_count = 0

    def set_dm_toggle_rate(self, rate: int):
        """Number of averaging windows between dual-mode flips."""
        self._dm_toggle_rate = rate

    def toggle_dm_mode(self):
        self.dm_on = not self.dm_on

    @property
    def dm_countdown(self) -> int:
        return int(self._dm_toggle_rate - self._dm_count)

    def set_cutoff(self, band: str, mode: int, cutoff: float):
        """band: 'low' | 'high'; mode: 0 (quiet), 1 or 2."""
        self._thresholds[band][mode] = cutoff
