#ifndef POWER_H
#define POWER_H
// Panel power policy (TFT_PROTOCOL.md §4): idle dim, sleep while LOGGING, LOCK countdown -> off.
#include <stdbool.h>
#include <stdint.h>

typedef enum { PW_FULL, PW_DIM, PW_COUNTDOWN, PW_ASLEEP } power_mode_t;

void power_init(void);
void power_activity(void);                       // touch or encoder: wake / restart timers
// Called every loop with the current link state; drives backlight, lcd_sleep and power messages.
void power_tick(bool logging, bool locked, bool state_changed, bool new_fault, bool link_lost);
power_mode_t power_mode(void);
int  power_countdown_left(void);                 // seconds left in the LOCK countdown, -1 if none
bool power_just_woke(void);                      // true once after leaving ASLEEP (UI repaints)

#endif
