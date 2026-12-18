"""Single momentary button to GND on a pulled-up GPIO. Short press -> toggle logging,
hold (>= hold_time) -> clean shutdown. Debounce handled by gpiozero."""

import logging

class ControlButton:
    def __init__(self, pin, on_short, on_long, hold_time=3.0):
        self.on_short, self.on_long = on_short, on_long
        self._held = False
        self.error = None
        try:
            from gpiozero import Button
            self._btn = Button(pin, pull_up=True, bounce_time=0.05, hold_time=hold_time)
            self._btn.when_held = self._held_cb
            self._btn.when_released = self._released_cb
            logging.getLogger("envlogger.button").info("button ready on GPIO%d (pressed now: %s)", pin, self._btn.is_pressed)
        except Exception as e:  # noqa: BLE001
            self._btn = None
            self.error = f"{type(e).__name__}: {e}"
            logging.getLogger("envlogger.button").error("BUTTON DISABLED - GPIO unavailable: %s", self.error)

    def _held_cb(self):
        logging.getLogger("envlogger.button").info("button held")
        self._held = True
        self.on_long()

    def _released_cb(self):
        if self._held:
            self._held = False
            return
        logging.getLogger("envlogger.button").info("button short press")
        self.on_short()
