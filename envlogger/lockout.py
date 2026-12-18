"""Panel lock-out key switch.

A two-position key switch between a pulled-up GPIO and GND. When LOCKED the front panel (touch
and encoder) is display-only and the daemon refuses every `cmd` from it; optionally the physical
start/stop button is ignored as well (`lock_button`). The web interface is never locked - it needs
a password, not a fingertip, and is how a remote operator recovers if the key is lost.

The Pi is authoritative: the TFT learns the state from `status.locked` and greys its controls, but
even a panel with stale knowledge cannot act, because the refusal happens here. State changes are
audited. If the GPIO backend fails the panel stays UNLOCKED (fail-open) and E54 is raised by the
GPIO check in main, so the failure is visible rather than silently locking the operator out.
"""
import logging

log = logging.getLogger("envlogger.lockout")

class PanelLock:
    def __init__(self, pin, closed_is_locked=True, on_change=None):
        self.error = None
        self.closed_is_locked = closed_is_locked
        self.on_change = on_change
        try:
            from gpiozero import Button
            self._sw = Button(pin, pull_up=True, bounce_time=0.1)
            self._sw.when_pressed = self._changed
            self._sw.when_released = self._changed
            log.info("lock-out key on GPIO%d: %s", pin, "LOCKED" if self.locked else "unlocked")
        except Exception as e:  # noqa: BLE001
            self._sw = None
            self.error = f"{type(e).__name__}: {e}"
            log.error("LOCK-OUT DISABLED (panel stays unlocked): %s", self.error)

    @property
    def locked(self):
        if self._sw is None: return False
        closed = self._sw.is_pressed
        return closed if self.closed_is_locked else not closed

    def _changed(self):
        log.info("panel %s", "LOCKED" if self.locked else "UNLOCKED")
        if self.on_change: self.on_change(self.locked)
