// Backlight and panel-sleep state machine. The policy values come from the Pi (hello.power);
// the firmware only enforces them. Nothing here ever generates a command to the logger.
#include "hw.h"
#include "lcd.h"
#include "proto.h"
#include "power.h"

static power_mode_t mode = PW_FULL;
static uint32_t last_activity_ms;     // touch / encoder
static uint32_t countdown_started_ms; // LOCK countdown
static bool was_locked, woke_flag, asleep_reported;

static void apply(power_mode_t m)
{
  if (m == mode) return;
  if (mode == PW_ASLEEP) { lcd_sleep(false); woke_flag = true; }
  mode = m;
  switch (m) {
    case PW_FULL:      backlight_set(100); break;
    case PW_DIM:       backlight_set(30); break;
    case PW_COUNTDOWN: backlight_set(100); break;
    case PW_ASLEEP:
      backlight_set(L.locked ? 0 : L.power.sleep_backlight_pct);  // LOCK is always fully dark
      lcd_sleep(true);
      break;
  }
  bool low = m == PW_ASLEEP;
  if (low != asleep_reported) { asleep_reported = low; proto_send_power(low); }
}

void power_init(void)
{
  last_activity_ms = millis();
  mode = PW_FULL;
  backlight_set(100);
}

void power_activity(void)
{
  uint32_t now = millis();
  last_activity_ms = now;
  if (L.locked) {
    // a touch while locked is a peek: wake, then count down again
    countdown_started_ms = now;
    apply(PW_COUNTDOWN);
  } else {
    apply(PW_FULL);
  }
}

void power_tick(bool logging, bool locked, bool state_changed, bool new_fault, bool link_lost)
{
  uint32_t now = millis();
  uint32_t since = now - last_activity_ms;

  // things that wake the panel without a touch
  if (state_changed || link_lost || (new_fault && L.power.wake_on_fault)) {
    if (locked) { countdown_started_ms = now; apply(PW_COUNTDOWN); }
    else { last_activity_ms = now; apply(PW_FULL); }
  }

  if (locked) {
    if (!was_locked) { countdown_started_ms = now; apply(PW_COUNTDOWN); }  // key just turned to LOCK
    was_locked = true;
    if (mode == PW_COUNTDOWN && now - countdown_started_ms >= (uint32_t)L.power.lock_off_s * 1000u) apply(PW_ASLEEP);
    else if (mode != PW_COUNTDOWN && mode != PW_ASLEEP) { countdown_started_ms = now; apply(PW_COUNTDOWN); }
    return;
  }
  if (was_locked) { was_locked = false; last_activity_ms = now; apply(PW_FULL); return; }  // UNLOCK: on at once

  // not locked: idle dim always, sleep only while LOGGING
  if (logging && L.power.sleep_s > 0 && since >= (uint32_t)L.power.sleep_s * 1000u) apply(PW_ASLEEP);
  else if (mode == PW_ASLEEP && !logging) apply(PW_FULL);  // session ended while asleep: wake and stay awake
  else if (mode != PW_ASLEEP && L.power.idle_dim_s > 0 && since >= (uint32_t)L.power.idle_dim_s * 1000u) apply(PW_DIM);
  else if (mode == PW_DIM && since < (uint32_t)L.power.idle_dim_s * 1000u) apply(PW_FULL);
}

power_mode_t power_mode(void) { return mode; }

int power_countdown_left(void)
{
  if (mode != PW_COUNTDOWN) return -1;
  uint32_t el = millis() - countdown_started_ms;
  uint32_t total = (uint32_t)L.power.lock_off_s * 1000u;
  return el >= total ? 0 : (int)((total - el + 999) / 1000);
}

bool power_just_woke(void)
{
  bool w = woke_flag;
  woke_flag = false;
  return w;
}
