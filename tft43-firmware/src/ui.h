#ifndef UI_H
#define UI_H
#include <stdbool.h>

typedef enum { SCR_HOME, SCR_TIME, SCR_GPS, SCR_SKY, SCR_ENV, SCR_MOTION, SCR_USB, SCR_FAULTS, SCR_SYSTEM } screen_t;

void ui_init(void);
// One UI step: current touch state, encoder detents since last call, encoder button state.
void ui_step(bool touch_down, int x, int y, int enc_delta, bool enc_btn);
void ui_show(screen_t s);            // also used by the simulator for screenshots
screen_t ui_screen(void);
extern bool ui_request_calibration;  // set from the SYSTEM screen

#endif
