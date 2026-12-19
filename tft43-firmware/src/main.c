// envlogger front panel: firmware for the BigTreeTech TFT43 V3.0 that renders what the
// Raspberry Pi logger daemon publishes over the "RS232" (3.3 V TTL) header and asks it to
// start / stop / shut down. Contract: data-logger/docs/TFT_PROTOCOL.md.
#include "board.h"
#include "hw.h"
#include "lcd.h"
#include "gfx.h"
#include "touch.h"
#include "uart.h"
#include "proto.h"
#include "ui.h"

static void splash(void)
{
  gfx_fill(0, 0, LCD_WIDTH, LCD_HEIGHT, C_BG);
  gfx_text_box(&font_large, 0, 90, LCD_WIDTH, 40, ALIGN_CENTER, "envlogger", C_ACCENT, C_BG);
  gfx_text_box(&font_small, 0, 136, LCD_WIDTH, 22, ALIGN_CENTER, "panel " FW_VERSION "  hold the screen now to recalibrate touch", C_DIM, C_BG);
}

int main(void)
{
  hw_init();
  lcd_init();
  touch_init();
  splash();

  // Calibrate on first start, or when the screen is held during the splash.
  uint32_t t0 = millis();
  bool held = false;
  while (millis() - t0 < 1200) if (touch_pen_down()) held = true;
  if (!touch_has_calibration() || held) {
    while (touch_pen_down()) {}
    touch_calibrate();
  }

  uart_init(LINK_BAUD);
  ui_init();

  uint32_t last_touch = 0;
  bool down = false;
  int x = 0, y = 0;
  for (;;) {
    proto_poll();
    uint32_t now = millis();
    if (now - last_touch >= 10) {
      last_touch = now;
      int tx, ty;
      if (touch_read(&tx, &ty)) { down = true; x = tx; y = ty; }
      else if (!touch_pen_down()) down = false;  // keep "down" through a noisy sample
    }
    bool btn;
    int delta = encoder_read(&btn);
    ui_step(down, x, y, delta, btn);
    if (ui_request_calibration) {
      ui_request_calibration = false;
      touch_calibrate();
      ui_show(SCR_SYSTEM);
    }
  }
}
