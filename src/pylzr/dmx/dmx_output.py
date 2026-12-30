import ipaddress
import itertools
import socket
import threading
from collections.abc import Callable, Sequence

from PyQt5.QtCore import QObject, QTimer, Qt, pyqtSignal

from ..core import DMX_CHANNELS, DMX_DEFAULT_NODE_IP, DMX_REFRESH_HZ
from ..core.app_logger import Tone, get_logger
from ..core.clock import FrameClock, FrameSource, FrameTime
from ..core.cues import Cue
from .artnet   import ARTNET_PORT, PollReply, PortAddress, build_artdmx, next_sequence
from .nodes    import NodeWatch
from .udp      import UdpSender
from .universe import DMXUniverse

log = get_logger('dmx')

_BLACKOUT = bytes(DMX_CHANNELS)

# A blackout is sent this many times, so one lost UDP datagram can't leave
# the laser on its last look. Each copy has its own sequence number.
# ASSUMPTION(Q5): back to back rather than spread over ticks, since the timer
# may be what failed (docs/design/safety-phase.md, open question Q5).
BLACKOUT_REPEATS = 3

_PANIC_LOCK_TIMEOUT_S = 0.005   # panic() waits at most this long for a send in progress (one sendto: microseconds)
_PANIC_RETRY_TIMEOUT_S = 0.1    # if it gave up, it then waits this long for that send to finish, to black out after it

# While sending, ask the node "are you there?" every 3 s (Art-Net suggests
# 2.5–3 s); an answer counts for 10 s, so one lost reply doesn't matter.
PING_TICKS   = 3 * DMX_REFRESH_HZ
ANSWER_TICKS = 10 * DMX_REFRESH_HZ

# The frame source (docs/design/frame-clock.md). ASSUMPTION(Q37): a slower
# source is only counted and logged; its frame still goes out, late.
SOURCE_BUDGET_MS    = 10
MAX_SOURCE_FAILURES = 3     # failed frames in a row: emergency stop (panic())

# Address blocks that can't share a network segment. Packets for a node in
# one block leaving from an address in another went to a router, not down
# the node's cable (typically: cable unplugged, Wi-Fi still up).
_BLOCKS = [ipaddress.ip_network(n) for n in
           ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16', '127.0.0.0/8')]


def _block(address: str) -> ipaddress.IPv4Network | None:
    ip = ipaddress.IPv4Address(address)
    return next((net for net in _BLOCKS if ip in net), None)


def status_for(error: str | None, source: str | None, node_ip: str,
               answered_by: str | None) -> tuple[str, str]:
    """The (state, detail) to show while sending, from: the last send error,
    the local address packets leave from (None: no route), and the name of
    the node if it answered recently. Problems come first: an answer from
    the node doesn't make a send error or a wrong route any better."""
    if error:
        return 'error', error
    if source is None:
        return 'error', 'no route to node'
    if _block(source) != _block(node_ip):
        return 'warning', f'via {source} — check cable / IP'
    if answered_by:
        return 'connected', f'{answered_by} answered · via {source}'
    return 'sending', f'via {source}'


class DMXOutput(QObject):
    """DMX over Art-Net to one node (a core.protocols.CueOutput).

    Holds a DMXUniverse and, while started, sends it to the node
    DMX_REFRESH_HZ times a second (DMX is a continuous stream: the node and
    fixtures expect the whole frame over and over). Everything runs on the
    GUI thread except panic(), which any thread may call; one send takes
    microseconds.

    start() / stop() control sending; stop() and close() send the blackout
    frame BLACKOUT_REPEATS times first, so the laser goes dark rather than
    holding its last look even if a datagram is lost.
    set_test_values() / clear_test_values() drive the universe's override
    layer (the channel tester).
    panic() is the emergency stop (docs/design/safety-phase.md): from the
    moment it starts only dark frames go out, until a start() that comes after
    a stop(); it sends the blackout BLACKOUT_REPEATS times at once, from
    whatever thread calls it, then has this object's thread run stop().

    status_changed(state, detail) is emitted only when either changes:
      'off'        not sending                         'Off'
      'connected'  sending, and the node answered      'CR011R answered · via 10.201.6.50'
                   in the last 10 s
      'sending'    packets leave towards the node,     'via 10.201.6.50'
                   no answer (yet)
      'warning'    they leave from an address on a     'via 192.168.1.20 — check cable / IP'
                   different network (likely a router)
      'error'      the OS refused to send              'network unreachable'
    UDP has no acknowledgement, so 'sending' alone doesn't prove the node is
    there. Given a discovery (a NodeDiscovery, or anything with ping(ip) and
    a reply_received(PollReply) signal), the node is asked every 3 s while
    sending, and its answers make the state 'connected'. Some nodes never
    answer; they stay 'sending' and work just the same.

    send() accepts cues so DMX can stand in for MIDI. It hands them to the
    cue handler (the scene player) and does nothing without one.

    The base layer comes from the frame source (set_frame_source; D3: the
    scene player's frame), asked on every tick with that tick's FrameTime from
    one clock restarted by start(). Without one, the base stays as it is. A
    failing source holds the last look (the frame still goes out);
    MAX_SOURCE_FAILURES in a row call panic(). A source slower than
    SOURCE_BUDGET_MS is counted: frame_overrun(late frames since start()),
    and start() emits 0. The first failure and the first late frame after
    each start() are logged.
    """

    status_changed = pyqtSignal(str, str)   # state, detail
    frame_overrun  = pyqtSignal(int)        # frames late because of the source, since start(); start() emits 0
    _stop_requested = pyqtSignal()           # from panic(), any thread: stop() runs on this object's thread

    def __init__(self, node_ip: str = DMX_DEFAULT_NODE_IP, port: PortAddress | None = None,
                 parent: QObject | None = None,
                 socket_factory: Callable[..., socket.socket] = socket.socket,
                 discovery=None, clock: FrameClock | None = None):
        """port: Net:SubNet:Universe (default 0:0:0). An invalid node_ip
        raises ValueError. discovery: see above; None = never ask the node.
        clock: the frame clock (tests inject one)."""
        super().__init__(parent)
        self.universe = DMXUniverse()
        self.port = port or PortAddress()
        self._socket_factory = socket_factory
        self._sender = UdpSender(node_ip, ARTNET_PORT, socket_factory)
        self._sequence = 0
        self._ticks = 0
        self._source: str | None = None
        self._closed = False
        self._send_lock = threading.Lock()   # one frame at a time: panic() (any thread) vs the GUI thread's sends
        # Emergency stop bookkeeping. Each panic() takes a new id first thing; only dark frames go out while
        # _panic_id != _resumed_id (_panicked). panic() writes only _panic_id, the GUI thread only the other two, so a
        # panic() can't be lost to a start() running at the same time.
        self._panic_ids   = itertools.count(1)
        self._panic_id    = 0                # the latest panic() (any thread)
        self._stopped_id  = 0                # the latest panic() a stop() has run after (GUI thread)
        self._resumed_id  = 0                # the latest panic() start() has resumed from (GUI thread)
        self._may_be_lit  = False            # True from just before start()'s first frame until stop()'s blackout
        self.state, self.detail = 'off', 'Off'
        self._cue_handler: Callable[[Cue], None] | None = None

        self._clock = clock if clock is not None else FrameClock()
        self._clock.start()                  # so a _tick() before start() works; start() restarts it
        self._frame_source: FrameSource | None = None
        self._source_failures = 0            # in a row
        self._failure_logged = False         # since start()
        self._overruns = 0                   # since start()

        self._discovery = discovery
        self._watch = NodeWatch(PING_TICKS, ANSWER_TICKS)
        self._answered_node: str | None = None    # node whose answer was last reported
        if discovery is not None:
            discovery.reply_received.connect(self._on_reply)

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)   # steady frame spacing
        self._timer.setInterval(round(1000 / DMX_REFRESH_HZ))
        self._timer.timeout.connect(self._tick)
        self._stop_requested.connect(self.stop, Qt.QueuedConnection)

    @property
    def node_ip(self) -> str:
        return self._sender.host

    @property
    def active(self) -> bool:
        return self._timer.isActive()

    @property
    def _panicked(self) -> bool:
        """True from the moment panic() starts until a stop() has run after it
        and then start(): until then _send() lets only dark frames out."""
        return self._panic_id != self._resumed_id

    # ── Lifecycle ───────────────────────────────────────────────────────

    def configure(self, node_ip: str, port: PortAddress) -> bool:
        """Send to a different node / universe. While active, the old target
        is blacked out first. An invalid IP is rejected (returns False) and
        nothing changes."""
        try:
            sender = UdpSender(node_ip, ARTNET_PORT, self._socket_factory)
        except ValueError:
            log.error(f'DMX: "{node_ip}" is not an IPv4 address')
            return False
        if self.active:
            self._blackout()
        self._sender.close()
        self._sender, self.port = sender, port
        self._watch.restart()           # a different node: its answers start afresh
        self._answered_node = None
        log.info(f'DMX: node {self.node_ip}, universe {port}', extra={'tone': Tone.MUTED})
        if self.active:
            self._check_route()
            self._tick()
        return True

    def start(self):
        if self._closed:
            raise RuntimeError('DMXOutput is closed')
        if self.active:
            return
        if self._panicked:
            if self._stopped_id == self._panic_id:
                log.info('DMX: sending again after the emergency stop', extra={'tone': Tone.ON})
            else:                       # its queued stop() hasn't run yet: this start() raced with it
                log.debug('DMX: start() during an emergency stop: only dark frames until its stop() has run')
        self._resumed_id = self._stopped_id   # resumes only from panics a stop() has run after
        self._ticks = 0
        self._watch.restart()
        self._clock.start()             # ASSUMPTION(Q39): frame time restarts with every start()
        self._source_failures, self._failure_logged, self._overruns = 0, False, 0
        self.frame_overrun.emit(0)
        self._check_route()
        self._may_be_lit = True         # before the first frame, so a panic() from now on blacks out
        self._timer.start()
        self._tick()                    # first frame now, not one interval later

    def stop(self):
        """Stop sending, after the blackout (sent BLACKOUT_REPEATS times).
        Does nothing if stopped. Ends any emergency stop that came before it:
        the next start() sends the show again."""
        self._stopped_id = self._panic_id     # first, even when stopped: a panic() after this read stays in force
        if not self.active:
            return
        self._timer.stop()
        self._blackout()
        self._may_be_lit = False
        self._answered_node = None
        self._set_status('off', 'Off')

    def close(self):
        """Stop (with blackout) and release the socket. Safe to call twice."""
        if self._closed:
            return
        self.stop()
        self._sender.close()
        self._closed = True

    def panic(self):
        """Emergency blackout, from any thread (the exception hook calls it).
        First stops every later show frame (only dark frames go out until a
        start() after a stop()); then, if the output may be lit, sends the
        blackout BLACKOUT_REPEATS times straight through the socket; then queues
        stop() on this object's thread (it blacks out once more and stops the
        timer: on the GUI thread's next event-loop pass, even if that thread is
        the one that raised). Uses only Python state before the sends, so it
        works at exit after the window and its Qt objects are gone. Never
        raises."""
        try:
            self._panic_id = next(self._panic_ids)         # first: from here on _send() lets only dark frames out
            if self._closed:
                log.debug('DMX: emergency stop: output closed, nothing to black out')
                return
            if not self._may_be_lit:                       # never started, or stop() already blacked out (M5)
                log.debug('DMX: emergency stop: not sending, nothing to black out')
            else:
                self._send_blackout_now()
            try:
                self._stop_requested.emit()                # always, so a start() racing with this one is stopped too
            except RuntimeError:                           # the Qt object is gone (at exit): nothing left to stop
                log.debug('DMX: emergency stop: Qt object gone, stop() not queued')
        except BaseException:
            log.exception('DMX: emergency stop failed')

    def _send_blackout_now(self):
        """panic()'s blackout: BLACKOUT_REPEATS dark frames under the send lock.
        If the lock isn't free within _PANIC_LOCK_TIMEOUT_S, the frames go out
        without it, and then, once the send holding it has finished (it may
        have been a show frame, going out after them), BLACKOUT_REPEATS more.
        Logs only after the lock is released."""
        errors = []
        locked = self._send_lock.acquire(timeout=_PANIC_LOCK_TIMEOUT_S)
        try:
            self._send_dark_frames(errors)
        finally:
            if locked:
                self._send_lock.release()
        attempts = BLACKOUT_REPEATS
        if not locked:                                     # a frame in flight may follow those: black out after it
            if self._send_lock.acquire(timeout=_PANIC_RETRY_TIMEOUT_S):
                try:
                    self._send_dark_frames(errors)
                    attempts += BLACKOUT_REPEATS
                finally:
                    self._send_lock.release()
                log.warning('DMX: emergency blackout sent without the send lock (a send seemed stuck), '
                            'then again once that send had finished')
            else:
                log.warning('DMX: emergency blackout sent without the send lock; the stuck send never finished, '
                            'so the queued stop() blacks out after it')
        for e in errors:
            log.error(f'DMX: emergency blackout frame not sent: {e!r}')
        log.warning(f'DMX: emergency blackout sent ({attempts - len(errors)} of {attempts} frames)',
                    extra={'tone': Tone.OFF})

    def _send_dark_frames(self, errors: list[Exception]):
        """BLACKOUT_REPEATS dark frames straight through the sender; errors are
        collected, not raised or logged (the caller may hold the send lock)."""
        sender, port = self._sender, self.port             # one read each: configure() may swap them
        for _ in range(BLACKOUT_REPEATS):
            try:
                self._sequence = next_sequence(self._sequence)
                sender.send(build_artdmx(_BLACKOUT, port, self._sequence))
            except Exception as e:
                errors.append(e)

    # ── Content ─────────────────────────────────────────────────────────

    def set_test_values(self, start: int, values: Sequence[int]):
        """Manual channel values (the channel tester), shown over the show
        until clear_test_values()."""
        self.universe.set_overrides(start, values)

    def clear_test_values(self):
        self.universe.clear_overrides()

    def set_cue_handler(self, handler: Callable[[Cue], None] | None):
        """What send() hands cues to (D3: the scene player's on_cue). None:
        cues are only logged."""
        self._cue_handler = handler

    def set_frame_source(self, source: FrameSource | None):
        """What sets the base layer on every tick (D3: the scene player's
        frame). None: the base layer stays as it is."""
        self._frame_source = source
        self._source_failures = 0

    def send(self, cue: Cue):
        """A cue (a core.protocols.CueOutput). Goes to the cue handler while
        sending; otherwise, or with none installed, it's logged at DEBUG and
        nothing changes. An exception from the handler is not caught here: it
        reaches the exception hook (emergency stop)."""
        if self._cue_handler is None:
            log.debug(f'DMX: cue {cue!r} (no scene player yet — nothing to show)')
        elif not self.active:                       # e.g. after an emergency stop, until MIDI and back to DMX
            log.debug(f"DMX: cue {cue!r} not played: DMX isn't sending")
        else:
            self._cue_handler(cue)

    # ── Sending ─────────────────────────────────────────────────────────

    def _tick(self):
        self._ticks += 1
        if self._ticks % DMX_REFRESH_HZ == 0:     # once a second: has the route changed?
            self._check_route()
        if self._watch.tick() and self._discovery is not None:
            self._discovery.ping(self.node_ip)
        t = self._clock.tick()
        if self._frame_source is not None and not self._panicked:   # after panic(): the source may be the cause
            self._pull(t)
        self._send(self.universe.frame())

    def _pull(self, t: FrameTime):
        """Ask the frame source for this tick's base layer, timed."""
        began = self._clock.now()
        try:
            values = self._frame_source(t)
            if values is not None:
                self.universe.set_channels(values)      # all or nothing
        except Exception as e:
            self._source_failed(e)
        else:
            self._source_failures = 0
        self._check_budget(self._clock.now() - began)

    def _source_failed(self, error: Exception):
        """The last look is held; MAX_SOURCE_FAILURES in a row: emergency stop."""
        self._source_failures += 1
        if not self._failure_logged:
            self._failure_logged = True
            log.error(f'DMX: the frame source failed ({error!r}); the last look is held', exc_info=error)
        else:
            log.debug(f'DMX: the frame source failed again ({error!r})')
        if self._source_failures >= MAX_SOURCE_FAILURES:
            self._source_failures = 0
            log.error(f'DMX: the frame source failed {MAX_SOURCE_FAILURES} frames in a row: emergency stop. '
                      'Switch Control Mode to MIDI and back to DMX to send again.')
            self.panic()

    def _check_budget(self, seconds: float):
        if seconds * 1000 <= SOURCE_BUDGET_MS:
            return
        self._overruns += 1
        if self._overruns == 1:
            log.warning(f'DMX: the frame source took {seconds * 1000:.1f} ms (budget {SOURCE_BUDGET_MS} ms); '
                        'frames go out late (Settings → Performance counts them)')
        self.frame_overrun.emit(self._overruns)

    def _blackout(self):
        for _ in range(BLACKOUT_REPEATS):
            self._send(_BLACKOUT)

    def _on_reply(self, reply: PollReply):
        if self.active and reply.ip == self.node_ip:
            self._watch.heard(reply.short_name or reply.ip)
            self._update_status()

    def _send(self, data: bytes):
        with self._send_lock:                       # check and send as one step, so panic() can't slip in between
            if self._panicked and data != _BLACKOUT:
                return                              # after panic(): nothing but dark frames, until start()
            self._sequence = next_sequence(self._sequence)
            self._sender.send(build_artdmx(data, self.port, self._sequence))
        if self.active:                             # outside the lock: may emit signals and log
            self._update_status()

    def _check_route(self):
        self._source = self._sender.source_address()

    def _update_status(self):
        self._set_status(*status_for(self._sender.last_error, self._source, self.node_ip,
                                     self._watch.answered_by))

    def _set_status(self, state: str, detail: str):
        if (state, detail) == (self.state, self.detail):
            return
        changed_state = state != self.state
        self.state, self.detail = state, detail
        if changed_state:
            self._log_status()
        self.status_changed.emit(state, detail)

    def _log_status(self):
        target = f'{self.node_ip} (universe {self.port})'
        if self.state == 'connected':
            self._answered_node = self.node_ip
            log.info(f'DMX: {self._watch.answered_by} at {target} answered; sending via {self._source}',
                     extra={'tone': Tone.ON})
        elif self.state == 'sending' and self._answered_node == self.node_ip:
            self._answered_node = None
            log.warning(f'DMX: {target} stopped answering; still sending {self.detail}. '
                        'Check the node is on and its cable is plugged in.')
        elif self.state == 'sending':
            log.info(f'DMX: sending to {target} {self.detail}', extra={'tone': Tone.ON})
        elif self.state == 'warning':
            log.warning(f'DMX: packets for {target} leave via {self._source}, which is on a '
                        f"different network — is the node's cable plugged in and this computer's "
                        f'IP address set (see README)?')
        elif self.state == 'error':
            log.warning(f'DMX: cannot send to {target}: {self.detail}')
        else:
            log.info('DMX: output stopped (blackout sent)', extra={'tone': Tone.OFF})
