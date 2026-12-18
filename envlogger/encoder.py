"""Rotary encoder (KY-040 type: CLK, DT, SW) for the display. Turn = next/previous screen,
press = pin/unpin the current screen. Nothing destructive is on the encoder."""
import logging

log = logging.getLogger("envlogger.encoder")

class Encoder:
    def __init__(self, clk, dt, sw, on_turn, on_press):
        self.error = None
        try:
            from gpiozero import RotaryEncoder, Button
            self._enc = RotaryEncoder(clk, dt, max_steps=0, wrap=False, bounce_time=None)
            self._enc.when_rotated_clockwise = lambda: on_turn(+1)
            self._enc.when_rotated_counter_clockwise = lambda: on_turn(-1)
            self._btn = Button(sw, pull_up=True, bounce_time=0.05)
            self._btn.when_pressed = on_press
            log.info("encoder ready on CLK=%d DT=%d SW=%d", clk, dt, sw)
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
            log.error("ENCODER DISABLED: %s", self.error)
