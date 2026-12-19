// Screens, tabs, overlays and input for the envlogger front panel.
//
//   HOME    state, clock, session counters, START / STOP, hint line, USB fill bar
//   TIME    is my timestamp good? source ladder, offset, RTC, PPS
//   GPS     position, fix, SBAS                         SKY  polar plot + C/N0 bars
//   ENV     live sensor readings                        MOTION  |a|, axes, last shock
//   USB     stick size / fill / hours left              FAULTS  active codes with hints
//   SYSTEM  versions, IP, CPU, services, SHUTDOWN, touch calibration
//
// Rules (TFT_PROTOCOL.md §4): auto-home after 30 s unless PIN; a new FAULT jumps to FAULTS;
// red band on every screen while a FAULT is active; STOPPING is a full-screen "SAVING" that
// ignores input; no status for 5 s shows NO LINK; while status.locked touch/encoder only
// wake the panel. The Pi is the source of truth - this file never decides anything about
// logging, it only asks (start/stop/shutdown) and shows the answer.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "board.h"
#include "gfx.h"
#include "hw.h"
#include "proto.h"
#include "power.h"
#include "ui.h"

bool ui_request_calibration;

#define BAR_H   26          // header
#define BAND_H  24          // red fault band under the header
#define NAV_H   30          // tab row
#define NAV_Y   (LCD_HEIGHT - NAV_H)
#define AUTO_HOME_MS 30000u
#define TOAST_MS 2500u
#define C_PANEL2 RGB(50, 56, 70)

static const char * const SCREEN_NAMES[NSCREENS] = {"HOME", "TIME", "GPS", "SKY", "ENV", "MOTION", "USB", "FAULTS", "SYSTEM"};

// ---------------------------------------------------------------- buttons
enum { ST_NORMAL, ST_TAB, ST_TAB_ACTIVE, ST_GHOST };

typedef struct {
  int16_t x, y, w, h;
  uint8_t id, style;
  bool enabled;
  uint16_t color;
  char label[20];
} button_t;

#define MAX_BUTTONS 20
static button_t buttons[MAX_BUTTONS];
static int nbuttons, pressed = -1, focus = -1;

enum { B_NONE, B_TAB0, B_TAB_LAST = B_TAB0 + NSCREENS - 1, B_PIN, B_START, B_STOP, B_SHUTDOWN, B_CALIBRATE, B_YES, B_CANCEL };

static void add(int x, int y, int w, int h, uint8_t id, const char * label, uint16_t color, bool enabled)
{
  if (nbuttons >= MAX_BUTTONS) return;
  button_t * b = &buttons[nbuttons++];
  b->x = x; b->y = y; b->w = w; b->h = h; b->id = id; b->style = ST_NORMAL;
  b->enabled = enabled; b->color = color;
  snprintf(b->label, sizeof(b->label), "%s", label ? label : "");
}

static button_t * last_btn(void) { return &buttons[nbuttons - 1]; }

static void draw_button(const button_t * b, bool down, bool focused)
{
  uint16_t top, bottom, fg;
  if (b->style == ST_TAB || b->style == ST_TAB_ACTIVE) {
    bool act = b->style == ST_TAB_ACTIVE;
    uint16_t base = act ? C_PANEL2 : C_PANEL;
    gfx_fill(b->x, b->y, b->w, b->h, down ? gfx_darken(base, 40) : base);
    gfx_fill(b->x, b->y, 1, b->h, gfx_lighten(C_PANEL, 25));
    if (act) gfx_fill(b->x, b->y, b->w, 3, C_ACCENT);
    fg = act ? C_TEXT : C_DIM;
    gfx_text_box(&font_small, b->x + 1, b->y + 3, b->w - 1, b->h - 3, ALIGN_CENTER, b->label, fg, down ? gfx_darken(base, 40) : base);
    return;
  }
  if (b->style == ST_GHOST) {
    gfx_round(b->x, b->y, b->w, b->h, 6, C_BG, C_BG);
    gfx_frame(b->x, b->y, b->w, b->h, 1, focused ? C_ACCENT : C_DIM);
    gfx_text_box(&font_small, b->x + 2, b->y + 2, b->w - 4, b->h - 4, ALIGN_CENTER, b->label, focused ? C_ACCENT : C_DIM, C_BG);
    return;
  }
  uint16_t base = !b->enabled ? C_PANEL2 : b->color;
  gfx_bevel(b->x, b->y, b->w, b->h, 8, base, C_BG, down);
  gfx_bevel_face(base, down, &top, &bottom);
  fg = b->enabled ? (base == C_GREEN || base == C_ACCENT ? C_BLACK : C_TEXT) : C_DIM;
  const font_t * f = b->h >= 44 ? &font_medium : &font_small;
  if (gfx_text_width(f, b->label) > b->w - 10) f = &font_small;
  int d = down ? 1 : 0;
  gfx_text_on(f, b->x + (b->w - gfx_text_width(f, b->label)) / 2 + d, b->y + (b->h - f->h) / 2 + d, b->label, fg, top, bottom, b->y, b->h);
  if (focused) gfx_frame(b->x - 3, b->y - 3, b->w + 6, b->h + 6, 2, C_ACCENT);
}

// ---------------------------------------------------------------- state
typedef enum { OV_NONE, OV_CONFIRM } overlay_t;
typedef enum { FS_NONE, FS_BOOT, FS_SAVING, FS_NOLINK, FS_ASLEEP } fullscreen_t;

static screen_t screen = SCR_HOME;
static overlay_t overlay;
static fullscreen_t fullscreen = FS_BOOT;
static bool pinned;
static uint32_t last_input_ms;
static uint32_t layout_key = 0xFFFFFFFF;
static int drawn_screen = -1, drawn_overlay = -1, drawn_fs = -1;
static uint32_t status_seq_seen, faults_seq_seen, sky_seq_seen, ack_seq_seen, hello_seq_seen;
static char last_state[12];
static char fault_codes_seen[MAX_FAULTS][5];
static int nfault_codes_seen = -1;
static bool new_fault_flag;

// confirm dialog
static char confirm_title[40], confirm_text[48];
static uint8_t confirm_action;
static int pending_cmd_id;

// toast (short message over the content)
static char toast[48];
static uint32_t toast_until;
static bool toast_drawn;

// dynamic field cache: only repaint what changed
static char cache[32][56];
static void invalidate(void) { memset(cache, 0xFF, sizeof(cache)); }
static bool changed(int slot, const char * s)
{
  if (!strncmp(cache[slot], s, sizeof(cache[slot]))) return false;
  snprintf(cache[slot], sizeof(cache[slot]), "%s", s);
  return true;
}

static bool logging(void) { return !strcmp(L.state, "LOGGING"); }
static bool fault_active(void) { return !strcmp(L.worst, "FAULT"); }
static bool band_shown(void) { return fault_active() || power_countdown_left() >= 0; }
static int content_top(void) { return BAR_H + (band_shown() ? BAND_H : 0) + 6; }

static void show_toast(const char * s)
{
  snprintf(toast, sizeof(toast), "%s", s);
  toast_until = millis() + TOAST_MS;
  toast_drawn = false;
}

// text helpers: label (dim, small) + value (fg, font) at x,y, value box w wide
static void field(int x, int y, int w, const char * label, const char * value, const font_t * f, uint16_t fg, int slot)
{
  char key[72];
  snprintf(key, sizeof(key), "%s|%s|%04x", label, value, fg);
  if (!changed(slot, key)) return;
  gfx_text_box(&font_small, x, y, w, 14, ALIGN_LEFT, label, C_DIM, C_BG);
  gfx_text_box(f, x, y + 15, w, f->h + 2, ALIGN_LEFT, value, fg, C_BG);
}

static void line(int x, int y, int w, const char * s, const font_t * f, uint16_t fg, int slot)
{
  char key[72];
  snprintf(key, sizeof(key), "%s|%04x", s, fg);
  if (!changed(slot, key)) return;
  gfx_text_box(f, x, y, w, f->h + 2, ALIGN_LEFT, s, fg, C_BG);
}

static const char DASH[] = {(char)0x81, 0};
static const char * or_dash(const char * s) { return (s && s[0]) ? s : DASH; }

// ---------------------------------------------------------------- header, band, tabs
static uint16_t state_color(void)
{
  if (!strcmp(L.state, "READY")) return C_GREEN;
  if (!strcmp(L.state, "LOGGING")) return C_BLUE;
  if (!strcmp(L.state, "ERROR")) return C_RED;
  if (!strcmp(L.state, "SAFE_REMOVE")) return C_GREEN;
  if (!strcmp(L.state, "STOPPING") || !strcmp(L.state, "SHUTDOWN")) return C_ORANGE;
  return C_DIM;
}

static void header_static(void)
{
  gfx_fill(0, 0, LCD_WIDTH, BAR_H, C_PANEL);
  gfx_fill(0, BAR_H, LCD_WIDTH, 1, gfx_darken(C_PANEL, 120));
}

static void header_dynamic(void)
{
  char left[32];
  if (screen == SCR_HOME) snprintf(left, sizeof(left), "%s%s", logging() ? "\x83 " : "", L.state);   // ● LOGGING
  else snprintf(left, sizeof(left), "%s", SCREEN_NAMES[screen]);
  if (changed(30, left)) gfx_text_box(&font_medium, 8, 0, 230, BAR_H, ALIGN_LEFT, left, screen == SCR_HOME ? state_color() : C_ACCENT, C_PANEL);
  char right[40];
  snprintf(right, sizeof(right), "%s|%d|%d", L.tsrc, L.locked, pinned);
  if (changed(31, right)) {
    gfx_fill(240, 0, LCD_WIDTH - 240, BAR_H, C_PANEL);
    gfx_text_box(&font_small, 240, 0, LCD_WIDTH - 240 - 112, BAR_H, ALIGN_RIGHT, L.tsrc, C_TEXT, C_PANEL);
    if (L.locked) {
      gfx_round(LCD_WIDTH - 108, 4, 100, 18, 4, C_ACCENT, C_PANEL);
      gfx_text_box(&font_small, LCD_WIDTH - 108, 4, 100, 18, ALIGN_CENTER, "LOCKED", C_BLACK, C_ACCENT);
    } else {
      // PIN badge is a button (drawn by the layout); clear its area here
      gfx_fill(LCD_WIDTH - 108, 2, 100, BAR_H - 3, C_PANEL);
      layout_key = 0xFFFFFFFF;
    }
  }
}

static void band_draw(void)
{
  char s[56] = "";
  if (fault_active() && L.faults.n) snprintf(s, sizeof(s), "FAULT %s  %s", L.faults.f[0].code, L.faults.f[0].text);
  int cd = power_countdown_left();
  if (cd >= 0) snprintf(s, sizeof(s), "LOCKED \x81 screen off in %d", cd);
  if (!changed(29, s)) return;
  if (!s[0]) return;  // the content repaint clears the area when the band goes
  uint16_t bg = cd >= 0 ? C_ACCENT : C_RED, fg = cd >= 0 ? C_BLACK : C_WHITE;
  gfx_fill(0, BAR_H + 1, LCD_WIDTH, BAND_H - 1, bg);
  gfx_text_box(&font_medium, 0, BAR_H + 1, LCD_WIDTH, BAND_H - 1, ALIGN_CENTER, s, fg, bg);
}

static void nav_layout(void)
{
  // tab widths follow the label length (+1 cell of padding) so "MOTION" and "SYSTEM" fit
  int units = 0;
  for (int i = 0; i < NSCREENS; i++) units += (int)strlen(SCREEN_NAMES[i]) + 1;
  int acc = 0;
  for (int i = 0; i < NSCREENS; i++) {
    int u = (int)strlen(SCREEN_NAMES[i]) + 1;
    int x = acc * LCD_WIDTH / units, w = (acc + u) * LCD_WIDTH / units - x;
    acc += u;
    add(x, NAV_Y, w, NAV_H, B_TAB0 + i, SCREEN_NAMES[i], C_PANEL, true);
    last_btn()->style = (i == (int)screen) ? ST_TAB_ACTIVE : ST_TAB;
  }
  if (!L.locked) {
    add(LCD_WIDTH - 60, 4, 52, 18, B_PIN, pinned ? "PINNED" : "PIN", C_ACCENT, true);
    last_btn()->style = pinned ? ST_NORMAL : ST_GHOST;
  }
}

// ---------------------------------------------------------------- USB bar (HOME bottom edge)
static void usb_bar(void)
{
  char key[24];
  snprintf(key, sizeof(key), "%d|%d", L.usb.mounted, L.usb.pct10);
  if (!changed(28, key)) return;
  int y = NAV_Y - 12;
  gfx_fill(0, y - 14, LCD_WIDTH, 26, C_BG);
  if (!L.usb.mounted) return;
  int w = LCD_WIDTH - 16, fill = w * L.usb.pct10 / 1000;
  gfx_frame(8, y, w, 8, 1, C_DIM);
  gfx_fill(9, y + 1, fill > 1 ? fill - 1 : 0, 6, L.usb.pct10 < 800 ? C_GREEN : C_ORANGE);
  char s[16];
  snprintf(s, sizeof(s), "USB %d%%", L.usb.pct10 / 10);
  gfx_text_box(&font_small, LCD_WIDTH - 90, y - 15, 82, 14, ALIGN_RIGHT, s, C_DIM, C_BG);
}

// ---------------------------------------------------------------- HOME
static void home_layout(void)
{
  int top = content_top();
  if (!strcmp(L.state, "ERROR") || !strcmp(L.state, "READY") || !strcmp(L.state, "SAFE_REMOVE") || !strcmp(L.state, "INIT")) {
    bool can = L.ready && !L.locked;
    add(14, top + 108, 220, 52, B_START, "START LOGGING", C_GREEN, can);
  } else if (logging()) {
    add(14, top + 92, 220, 52, B_STOP, "STOP", C_RED, !L.locked);
  }
}

static void home_dynamic(void)
{
  int top = content_top();
  bool err = !strcmp(L.state, "ERROR") && L.faults.n && fault_active();
  if (err) {
    // fault card: code, text, hint, what it means
    const fault_t * f = &L.faults.f[0];
    char k[64];
    snprintf(k, sizeof(k), "%s%s", f->code, f->text);
    if (changed(0, k)) {
      gfx_fill(0, top, LCD_WIDTH, NAV_Y - top - 26, C_BG);
      gfx_text_box(&font_large, 14, top + 4, 18, font_big.h, ALIGN_LEFT, "E", C_RED, C_BG);
      gfx_text_box(&font_big, 34, top + 4, 3 * font_big.w, font_big.h, ALIGN_LEFT, f->code + 1, C_RED, C_BG);
      gfx_text_box(&font_large, 150, top + 10, LCD_WIDTH - 160, font_large.h, ALIGN_LEFT, f->text, C_TEXT, C_BG);
      gfx_text_box(&font_medium, 150, top + 44, LCD_WIDTH - 160, font_medium.h, ALIGN_LEFT, f->hint, C_ACCENT, C_BG);
      gfx_text_box(&font_small, 14, top + 80, LCD_WIDTH - 28, 16, ALIGN_LEFT, "Logging cannot start while a FAULT is active.", C_DIM, C_BG);
      gfx_text_box(&font_small, 14, top + 96, LCD_WIDTH - 28, 16, ALIGN_LEFT, "The red LED stays on until it clears.", C_DIM, C_BG);
    }
    char s[48];
    snprintf(s, sizeof(s), "disabled: %s", f->code);
    line(246, top + 126, 220, s, &font_small, C_DIM, 1);
    return;
  }
  if (logging()) {
    // clock, session, counters
    if (changed(0, L.utc)) gfx_text_box(&font_big, 14, top, 8 * font_big.w, font_big.h, ALIGN_LEFT, L.utc, C_TEXT, C_BG);
    char s[56];
    snprintf(s, sizeof(s), "%s", L.session);
    line(14, top + 58, 200, s, &font_medium, C_DIM, 1);
    line(190, top + 56, 110, L.elapsed, &font_medium, C_TEXT, 2);
    snprintf(s, sizeof(s), "imu %9ld", L.imu_rows); line(300, top + 4, 176, s, &font_medium, C_TEXT, 3);
    snprintf(s, sizeof(s), "env %9ld", L.env_rows); line(300, top + 30, 176, s, &font_medium, C_TEXT, 4);
    snprintf(s, sizeof(s), "peak %s", or_dash(L.peak_g)); line(300, top + 56, 176, s, &font_medium, C_TEXT, 5);
    line(300, top + 82, 176, L.motion.shock[0] ? L.motion.shock : "", &font_small, C_ORANGE, 6);
    line(246, top + 100, 230, "touch STOP, then confirm", &font_small, C_DIM, 7);
    line(14, band_shown() ? top + 128 : top + 154, 300, L.ticker, &font_small, C_ORANGE, 8);
  } else {
    if (changed(0, L.utc)) gfx_text_box(&font_big, 14, top, 8 * font_big.w, font_big.h, ALIGN_LEFT, L.utc, C_TEXT, C_BG);
    char s[56];
    snprintf(s, sizeof(s), "%s UTC", L.date); line(16, top + 58, 200, s, &font_medium, C_DIM, 1);
    if (L.gps_fitted) snprintf(s, sizeof(s), "GPS %s  %d/%d", L.gps.fix, L.gps.used, L.gps.seen); else snprintf(s, sizeof(s), "no GPS fitted");
    line(290, top + 4, 186, s, &font_small, C_TEXT, 2);
    snprintf(s, sizeof(s), "SBAS %s  PPS %s", L.gps.sbas ? "on" : "off", L.time.pps); line(290, top + 24, 186, s, &font_small, C_TEXT, 3);
    snprintf(s, sizeof(s), L.usb.mounted ? "USB ok  %s free" : "no USB stick", L.usb.free); line(290, top + 44, 186, s, &font_small, L.usb.mounted ? C_TEXT : C_ORANGE, 4);
    line(290, top + 64, 186, L.ticker, &font_small, C_ORANGE, 5);
    line(246, top + 118, 230, "the button works too", &font_small, C_DIM, 6);
    line(14, top + 168, 360, L.hint, &font_small, C_DIM, 7);
  }
  usb_bar();
}

// ---------------------------------------------------------------- TIME
static void time_dynamic(void)
{
  int top = content_top();
  if (changed(0, L.time.utc)) gfx_text_box(&font_big, 14, top, 8 * font_big.w, font_big.h, ALIGN_LEFT, L.time.utc, C_TEXT, C_BG);
  char s[48];
  snprintf(s, sizeof(s), "UTC  %s", L.time.date); line(14, top + 58, 230, s, &font_small, C_DIM, 1);
  field(262, top + 4, 210, "local", L.time.local, &font_medium, C_TEXT, 2);
  bool good = L.time.gps_synced;
  field(14, top + 84, 120, "source", L.time.src, &font_medium, good ? C_GREEN : C_ORANGE, 3);
  field(140, top + 84, 110, "offset", or_dash(L.time.offset), &font_medium, good ? C_GREEN : C_TEXT, 4);
  field(262, top + 84, 100, "RTC", or_dash(L.time.rtc), &font_medium, !strcmp(L.time.rtc, "present") ? C_GREEN : C_ORANGE, 5);
  field(372, top + 84, 100, "PPS", or_dash(L.time.pps), &font_medium, !strcmp(L.time.pps, "pulsing") ? C_GREEN : C_DIM, 6);
  // ladder
  static const char * const ladder[] = {"GPS+PPS", "GPS", "BROWSER-SET", "RTC", "SYSCLOCK-UNSET"};
  static const char * const ladder_short[] = {"GPS+PPS", "GPS", "BROWSER", "RTC", "UNSET"};
  line(14, top + 132, 60, "ladder", &font_small, C_DIM, 7);
  for (int i = 0; i < 5; i++) {
    bool cur = !strcmp(L.time.src, ladder[i]);
    snprintf(s, sizeof(s), "%s %s", cur ? "\x84" : " ", ladder_short[i]);   // ►
    line(14 + i * 92, top + 148, 92, s, &font_small, cur ? C_TEXT : C_DIM, 8 + i);
  }
  line(14, top + 172, LCD_WIDTH - 28, good ? "timestamps are GPS-disciplined" : "timestamps come from the Pi clock; set it from the web page or wait for GPS", &font_small, good ? C_GREEN : C_ORANGE, 13);
}

// ---------------------------------------------------------------- GPS
static void gps_dynamic(void)
{
  int top = content_top();
  if (!L.gps_fitted) { line(14, top + 20, 400, "GPS not fitted on this build", &font_medium, C_DIM, 0); return; }
  line(14, top, 240, or_dash(L.gps.lat), &font_large, C_TEXT, 0);
  line(14, top + 38, 240, or_dash(L.gps.lon), &font_large, C_TEXT, 1);
  char s[48];
  snprintf(s, sizeof(s), "%s  %d/%d sats", L.gps.fix, L.gps.used, L.gps.seen);
  field(262, top + 2, 210, "fix", s, &font_medium, strcmp(L.gps.fix, "3D") ? C_ORANGE : C_GREEN, 2);
  snprintf(s, sizeof(s), "HDOP %s   alt %s", or_dash(L.gps.hdop), or_dash(L.gps.alt)); line(262, top + 46, 210, s, &font_small, C_TEXT, 3);
  snprintf(s, sizeof(s), "%s   track %s", or_dash(L.gps.spd), or_dash(L.gps.trk)); line(262, top + 64, 210, s, &font_small, C_TEXT, 4);
  field(14, top + 88, 240, "SBAS", L.gps.sbas ? "applied" : "not applied", &font_medium, L.gps.sbas ? C_GREEN : C_ORANGE, 5);
  field(262, top + 88, 210, "quality", or_dash(L.gps.qual), &font_medium, C_TEXT, 6);
  field(14, top + 130, 240, "gpsd", L.gps.gpsd ? "up" : "DOWN", &font_medium, L.gps.gpsd ? C_GREEN : C_RED, 7);
  field(262, top + 130, 210, "position logging", "on \x86 nmea.log, gps.csv", &font_small, C_TEXT, 8);
}

// ---------------------------------------------------------------- SKY
static uint16_t gnss_color(char g)
{
  switch (g) {
    case 'G': return RGB(80, 170, 255);
    case 'E': return RGB(255, 110, 170);
    case 'R': return RGB(255, 150, 60);
    case 'C': return RGB(200, 120, 255);
    case 'S': return RGB(60, 210, 110);
    case 'J': return RGB(240, 240, 80);
    default: return C_DIM;
  }
}

// integer sin/cos table, 0..359 degrees, scaled 1000
static int isin(int deg)
{
  static const int16_t q[91] = {0,17,35,52,70,87,105,122,139,156,174,191,208,225,242,259,276,292,309,326,342,358,375,391,407,423,438,454,469,485,500,515,530,545,559,574,588,602,616,629,643,656,669,682,695,707,719,731,743,755,766,777,788,799,809,819,829,839,848,857,866,875,883,891,899,906,914,921,927,934,940,946,951,956,961,966,970,974,978,982,985,988,990,993,995,996,998,999,999,1000,1000};
  deg %= 360; if (deg < 0) deg += 360;
  if (deg <= 90) return q[deg];
  if (deg <= 180) return q[180 - deg];
  if (deg <= 270) return -q[deg - 180];
  return -q[360 - deg];
}
static int icos(int deg) { return isin(deg + 90); }

static void sky_draw(void)
{
  int top = content_top();
  gfx_fill(0, top, LCD_WIDTH, NAV_Y - top, C_BG);
  if (!L.gps_fitted) { gfx_text_box(&font_medium, 14, top + 20, 400, 30, ALIGN_LEFT, "GPS not fitted on this build", C_DIM, C_BG); return; }
  int cx = 118, cy = top + (NAV_Y - top) / 2 - 4, R = 92;
  if (cy - R < top + 10) { R = cy - top - 10; }
  uint16_t grid = RGB(70, 76, 90);
  gfx_circle(cx, cy, R, grid, false); gfx_circle(cx, cy, R * 2 / 3, grid, false); gfx_circle(cx, cy, R / 3, grid, false);
  gfx_hline(cx - R, cy, 2 * R + 1, grid); gfx_fill(cx, cy - R, 1, 2 * R + 1, grid);
  gfx_text_box(&font_small, cx - 5, cy - R - 16, 10, 14, ALIGN_CENTER, "N", C_DIM, C_BG);
  for (int i = 0; i < L.sky.n; i++) {
    const sat_t * s = &L.sky.sat[i];
    if (s->el < 0 || s->az < 0) continue;
    int rr = R * (90 - s->el) / 90;
    int x = cx + rr * isin(s->az) / 1000, y = cy - rr * icos(s->az) / 1000;
    uint16_t c = gnss_color(s->gnss);
    gfx_circle(x, y, 6, c, s->used);
    if (!s->used) gfx_circle(x, y, 5, c, false);
    char n[4]; snprintf(n, sizeof(n), "%d", s->prn % 100);
    // tiny label inside the dot: 2 digits of font_small do not fit a 12 px dot, so label beside it
    gfx_text(&font_small, x + 8, y - 8, n, c, C_BG);
  }
  // C/N0 bars, right half
  int x0 = 236, base = NAV_Y - 36, hmax = base - (top + 22), bw = 10;
  gfx_text_box(&font_small, x0, top, 120, 14, ALIGN_LEFT, "C/N0 dB-Hz", C_DIM, C_BG);
  int nbars = L.sky.n > 22 ? 22 : L.sky.n;
  for (int i = 0; i < nbars; i++) {
    const sat_t * s = &L.sky.sat[i];
    int h = (s->cn0 > 50 ? 50 : s->cn0) * hmax / 50, bx = x0 + i * (bw + 1);
    uint16_t c = gnss_color(s->gnss);
    if (h > 0) { if (s->used) gfx_fill(bx, base - h, bw, h, c); else gfx_frame(bx, base - h, bw, h, 1, c); }
    else gfx_hline(bx, base, bw, c);
  }
  // legend
  static const struct { char g; const char * n; } leg[] = {{'G', "GPS"}, {'E', "GAL"}, {'R', "GLO"}, {'S', "SBAS"}, {'J', "QZSS"}};
  int lx = x0;
  for (unsigned i = 0; i < sizeof(leg) / sizeof(leg[0]); i++) {
    gfx_fill(lx, base + 8, 8, 8, gnss_color(leg[i].g));
    gfx_text(&font_small, lx + 11, base + 4, leg[i].n, C_DIM, C_BG);
    lx += 46;
  }
  char s[40];
  snprintf(s, sizeof(s), "%d/%d used  %s", L.sky.used, L.sky.seen, L.sky.fix);
  gfx_text_box(&font_small, x0, base + 22, 240, 14, ALIGN_LEFT, s, C_TEXT, C_BG);
  gfx_text_box(&font_small, 14, NAV_Y - 18, 200, 14, ALIGN_LEFT, "filled = used in fix", C_DIM, C_BG);
}

static void sky_dynamic(void)
{
  if (L.sky_seq != sky_seq_seen) { sky_seq_seen = L.sky_seq; sky_draw(); }
}

// ---------------------------------------------------------------- ENV
static void env_dynamic(void)
{
  int top = content_top();
  if (!L.env.have) { line(14, top + 20, 400, "no environmental sensors read yet", &font_medium, C_DIM, 0); return; }
  line(14, top, 100, "air", &font_small, C_DIM, 0);
  line(14, top + 16, 230, or_dash(L.env.air), &font_large, C_TEXT, 1);
  line(262, top, 100, "humidity", &font_small, C_DIM, 2);
  line(262, top + 16, 200, or_dash(L.env.rh), &font_large, C_TEXT, 3);
  line(14, top + 64, 200, "probes (DS18B20)", &font_small, C_DIM, 4);
  char s[40];
  for (int i = 0; i < MAX_PROBES; i++) {
    if (i < L.env.nprobes) snprintf(s, sizeof(s), "#%d  %s", i + 1, L.env.probe[i]); else s[0] = 0;
    line(14, top + 82 + i * 26, 230, s, &font_medium, C_TEXT, 5 + i);
  }
  if (!L.env.nprobes) line(14, top + 82, 230, "no DS18B20 probe", &font_medium, C_DIM, 5);
  line(262, top + 64, 200, "IMU die", &font_small, C_DIM, 9);
  line(262, top + 82, 200, or_dash(L.env.imu), &font_medium, C_TEXT, 10);
  snprintf(s, sizeof(s), "%s \x82 %d probe%s", L.env.air[0] ? "DHT22 ok" : "DHT22 \x81", L.env.nprobes, L.env.nprobes == 1 ? "" : "s");
  line(262, top + 118, 210, s, &font_small, L.env.air[0] ? C_GREEN : C_ORANGE, 11);
  line(14, top + 176, LCD_WIDTH - 28, "refresh: 5 s while idle, every sample while logging", &font_small, C_DIM, 12);
}

// ---------------------------------------------------------------- MOTION
static void motion_dynamic(void)
{
  int top = content_top();
  if (!L.motion.have) { line(14, top + 20, 400, "IMU not available", &font_medium, C_DIM, 0); return; }
  line(14, top, 120, "|a| peak", &font_small, C_DIM, 0);
  line(14, top + 16, 230, L.motion.peak, &font_large, C_TEXT, 1);
  line(262, top, 120, "rms", &font_small, C_DIM, 2);
  line(262, top + 16, 210, L.motion.rms, &font_large, C_TEXT, 3);
  static const char * const ax[3] = {"x", "y", "z"};
  const char * v[3] = {L.motion.ax, L.motion.ay, L.motion.az};
  for (int i = 0; i < 3; i++) {
    int x = 14 + i * 86;
    line(x, top + 64, 80, ax[i], &font_small, C_DIM, 4 + i);
    line(x, top + 80, 80, v[i], &font_medium, C_TEXT, 7 + i);
    // -1..+1 g meter
    char k[24]; snprintf(k, sizeof(k), "m%s", v[i]);
    if (changed(10 + i, k)) {
      gfx_fill(x, top + 110, 64, 8, C_BG); gfx_frame(x, top + 110, 64, 8, 1, C_DIM);
      int val = (int)(strtod(v[i], 0) * 30);
      if (val > 31) val = 31;
      if (val < -31) val = -31;
      if (val >= 0) gfx_fill(x + 32, top + 111, val, 6, C_BLUE); else gfx_fill(x + 32 + val, top + 111, -val, 6, C_BLUE);
    }
  }
  line(282, top + 64, 190, "gyro", &font_small, C_DIM, 13);
  line(282, top + 80, 190, or_dash(L.motion.gyro), &font_medium, C_TEXT, 14);
  line(14, top + 128, 250, "last shock", &font_small, C_DIM, 15);
  line(14, top + 144, 260, L.motion.shock[0] ? L.motion.shock : "none this session", &font_medium, L.motion.shock[0] ? C_ORANGE : C_DIM, 16);
  line(282, top + 128, 190, "mounting check", &font_small, C_DIM, 17);
  double az = strtod(L.motion.az, 0);
  line(282, top + 144, 190, (az > 0.97 && az < 1.03) ? "z \x85 1.00 \x86 level" : "tilt: z should read +1.00", &font_small, (az > 0.97 && az < 1.03) ? C_GREEN : C_ORANGE, 18);
}

// ---------------------------------------------------------------- USB
static void usb_dynamic(void)
{
  int top = content_top();
  if (!L.usb.mounted) { line(14, top + 20, 420, "no stick mounted (label ENVLOG, exFAT)", &font_medium, C_ORANGE, 0); return; }
  char s[48];
  snprintf(s, sizeof(s), "%d", L.usb.pct10 / 10);
  line(14, top, 90, s, &font_large, C_TEXT, 0);
  line(100, top + 10, 120, "% full", &font_medium, C_DIM, 1);
  snprintf(s, sizeof(s), "%s used of %s", L.usb.used, L.usb.total); line(262, top + 4, 210, s, &font_small, C_TEXT, 2);
  snprintf(s, sizeof(s), "%s free", L.usb.free); line(262, top + 24, 210, s, &font_small, C_TEXT, 3);
  line(262, top + 44, 210, L.usb.left[0] ? L.usb.left : "", &font_small, C_GREEN, 4);
  char k[16]; snprintf(k, sizeof(k), "%d", L.usb.pct10);
  if (changed(5, k)) {
    int y = top + 84, w = LCD_WIDTH - 28;
    gfx_fill(14, y, w, 26, C_BG); gfx_frame(14, y, w, 26, 1, C_DIM);
    gfx_fill(15, y + 1, (w - 2) * L.usb.pct10 / 1000, 24, L.usb.pct10 < 800 ? C_GREEN : C_ORANGE);
    for (int p = 25; p < 100; p += 25) gfx_fill(14 + w * p / 100, y + 1, 1, 24, C_BG);
  }
  snprintf(s, sizeof(s), "this session  %s   imu %ld   env %ld", L.usb.session[0] ? L.usb.session : DASH, L.imu_rows, L.env_rows);
  line(14, top + 122, LCD_WIDTH - 28, s, &font_small, C_TEXT, 6);
  line(14, top + 150, LCD_WIDTH - 28, logging() ? "do not remove while LOGGING \x81 use STOP first" : "safe to remove when the state is SAFE TO REMOVE", &font_small, logging() ? C_ORANGE : C_DIM, 7);
}

// ---------------------------------------------------------------- FAULTS
static void faults_draw(void)
{
  int top = content_top();
  gfx_fill(0, top, LCD_WIDTH, NAV_Y - top, C_BG);
  if (!L.faults.n) { gfx_text_box(&font_medium, 14, top + 20, 300, 30, ALIGN_LEFT, "no faults", C_GREEN, C_BG); return; }
  int rows = L.faults.n > 3 ? 3 : L.faults.n;
  for (int i = 0; i < rows; i++) {
    const fault_t * f = &L.faults.f[i];
    int y = top + i * 50;
    uint16_t col = !strcmp(f->cls, "FAULT") ? C_RED : !strcmp(f->cls, "WARN") ? C_ORANGE : C_DIM;
    gfx_round(8, y, LCD_WIDTH - 16, 44, 6, C_PANEL, C_BG);
    gfx_fill(8, y + 4, 6, 36, col);
    gfx_text(&font_medium, 24, y + 9, f->code, col, C_PANEL);
    gfx_text(&font_medium, 92, y + 4, f->text, C_TEXT, C_PANEL);
    gfx_text(&font_small, 92, y + 26, f->hint[0] ? f->hint : "logging unaffected", C_DIM, C_PANEL);
    gfx_text_box(&font_small, LCD_WIDTH - 80, y + 4, 64, 16, ALIGN_RIGHT, f->cls, col, C_PANEL);
  }
  char s[48];
  if (L.faults.n > rows) { snprintf(s, sizeof(s), "+%d more on the web Faults page", L.faults.n - rows); gfx_text(&font_small, 14, top + 150, s, C_DIM, C_BG); }
  gfx_text(&font_small, 14, top + 166, "FAULT = red LED on, logging blocked (E1x/E2x/E5x)", C_DIM, C_BG);
  gfx_text(&font_small, 14, top + 182, "WARN / INFO never stop logging \x82 full table on the web", C_DIM, C_BG);
}

static void faults_dynamic(void)
{
  if (L.faults_seq != faults_seq_seen) { faults_seq_seen = L.faults_seq; faults_draw(); }
}

// ---------------------------------------------------------------- SYSTEM
static void system_layout(void)
{
  int top = content_top();
  add(330, top + 110, 136, 40, B_SHUTDOWN, "SHUTDOWN", C_PANEL2, !L.locked && L.link);
  add(330, top + 156, 136, 32, B_CALIBRATE, "calibrate touch", C_PANEL2, true);
}

static void system_dynamic(void)
{
  int top = content_top();
  char s[48];
  snprintf(s, sizeof(s), "v%s", L.sys.ver[0] ? L.sys.ver : L.pi_ver);
  const struct { const char * k; const char * v; uint16_t c; } rows[] = {
    {"logger", s, C_TEXT},
    {"panel fw", "v" FW_VERSION, C_TEXT},
    {"IP", L.sys.ip, L.sys.web ? C_GREEN : C_TEXT},
    {"uptime", L.sys.up, C_TEXT},
    {"CPU", L.sys.cpu, C_TEXT},
    {"SD free", L.sys.sd_free, C_TEXT},
    {"gpsd / web", L.sys.gpsd ? (L.sys.web ? "up / up" : "up / DOWN") : (L.sys.web ? "down / up" : "down / DOWN"), (L.sys.gpsd && L.sys.web) ? C_GREEN : C_ORANGE},
    {"state", L.state, state_color()},
  };
  for (unsigned i = 0; i < sizeof(rows) / sizeof(rows[0]); i++) {
    int y = top + i * 20;
    line(14, y, 110, rows[i].k, &font_small, C_DIM, 2 * i);
    line(124, y, 200, or_dash(rows[i].v), &font_small, rows[i].c, 2 * i + 1);
  }
  char p[32];
  snprintf(p, sizeof(p), "proto %d%s", L.pi_proto, L.pi_proto == PROTO_VERSION ? " \x84" : L.pi_proto ? " MISMATCH" : "");
  line(330, top, 146, p, &font_small, L.pi_proto == PROTO_VERSION ? C_GREEN : C_ORANGE, 20);
  snprintf(s, sizeof(s), "https://%s \x82 user logger", L.sys.ip[0] ? L.sys.ip : "192.168.7.1");
  line(14, top + 168, 300, s, &font_small, C_DIM, 21);
}

// ---------------------------------------------------------------- overlays and full screens
static void confirm_layout(void)
{
  add(60, 134, 170, 50, B_YES, confirm_action == B_STOP ? "YES, STOP" : "YES, SHUT DOWN", C_RED, true);
  add(250, 134, 170, 50, B_CANCEL, "CANCEL", C_PANEL2, true);
}

static void confirm_static(void)
{
  gfx_fill(40, 60, 400, 140, C_PANEL);
  gfx_frame(40, 60, 400, 140, 2, C_ACCENT);
  gfx_text_box(&font_medium, 44, 70, 392, 30, ALIGN_CENTER, confirm_title, C_TEXT, C_PANEL);
  gfx_text_box(&font_small, 44, 100, 392, 20, ALIGN_CENTER, confirm_text, C_DIM, C_PANEL);
}

static void ask(const char * title, const char * text, uint8_t action)
{
  snprintf(confirm_title, sizeof(confirm_title), "%s", title);
  snprintf(confirm_text, sizeof(confirm_text), "%s", text);
  confirm_action = action;
  overlay = OV_CONFIRM;
  focus = 1;  // encoder starts on CANCEL; a turn moves it to YES
}

static void fullscreen_draw(void)
{
  gfx_fill(0, 0, LCD_WIDTH, LCD_HEIGHT, fullscreen == FS_SAVING ? RGB(60, 30, 0) : C_BG);
  switch (fullscreen) {
    case FS_BOOT:
      gfx_text_box(&font_large, 0, 80, LCD_WIDTH, 40, ALIGN_CENTER, "envlogger", C_ACCENT, C_BG);
      gfx_text_box(&font_small, 0, 126, LCD_WIDTH, 20, ALIGN_CENTER, "panel firmware " FW_VERSION " \x82 waiting for logger", C_DIM, C_BG);
      break;
    case FS_SAVING:
      gfx_text_box(&font_large, 0, 70, LCD_WIDTH, 44, ALIGN_CENTER, "SAVING", C_TEXT, RGB(60, 30, 0));
      gfx_text_box(&font_medium, 0, 124, LCD_WIDTH, 30, ALIGN_CENTER, "DO NOT REMOVE THE STICK", C_ACCENT, RGB(60, 30, 0));
      gfx_text_box(&font_small, 0, 170, LCD_WIDTH, 20, ALIGN_CENTER, "flushing files, writing checksums, unmounting", C_TEXT, RGB(60, 30, 0));
      break;
    case FS_NOLINK:
      gfx_fill(0, 0, LCD_WIDTH, BAR_H, C_PANEL);
      gfx_text_box(&font_medium, 8, 0, 200, BAR_H, ALIGN_LEFT, "NO LINK", C_RED, C_PANEL);
      gfx_text_box(&font_large, 0, 74, LCD_WIDTH, 40, ALIGN_CENTER, "NO LINK TO LOGGER", C_RED, C_BG);
      gfx_text_box(&font_small, 0, 138, LCD_WIDTH, 20, ALIGN_CENTER, "LEDs and the web page are still correct", C_DIM, C_BG);
      gfx_text_box(&font_small, 0, 158, LCD_WIDTH, 20, ALIGN_CENTER, "check the USB-TTL cable \x82 web Faults page shows E55", C_DIM, C_BG);
      break;
    default: break;
  }
}

static void fullscreen_dynamic(void)
{
  char s[48];
  if (fullscreen == FS_BOOT) {
    snprintf(s, sizeof(s), "%s", L.link ? L.hint : "waiting for the logger daemon");
    line(0, 160, LCD_WIDTH, s, &font_small, C_TEXT, 0);
  } else if (fullscreen == FS_NOLINK) {
    uint32_t age = (millis() - L.last_status_ms) / 1000;
    snprintf(s, sizeof(s), "no data from the Pi for %lu s", (unsigned long)age);
    char k[64]; snprintf(k, sizeof(k), "%s|%s", s, L.utc);
    if (changed(0, k)) {
      gfx_text_box(&font_medium, 0, 112, LCD_WIDTH, 24, ALIGN_CENTER, s, C_TEXT, C_BG);
      snprintf(s, sizeof(s), "panel fw " FW_VERSION " \x82 last status %s", L.utc[0] ? L.utc : DASH);
      gfx_text_box(&font_small, 0, 196, LCD_WIDTH, 20, ALIGN_CENTER, s, C_DIM, C_BG);
    }
  }
}

// ---------------------------------------------------------------- framework
static uint32_t make_key(void)
{
  uint32_t k = screen;
  uint32_t v[] = {overlay, fullscreen, L.locked, pinned, L.ready, logging(), band_shown(), L.link,
                  (uint32_t)(!strcmp(L.state, "ERROR")), (uint32_t)(!strcmp(L.state, "READY")), (uint32_t)(!strcmp(L.state, "SAFE_REMOVE")), (uint32_t)(!strcmp(L.state, "INIT"))};
  for (unsigned i = 0; i < sizeof(v) / sizeof(v[0]); i++) k = k * 31 + v[i];
  return k;
}

static void build_layout(void)
{
  nbuttons = 0;
  if (fullscreen != FS_NONE) return;
  if (overlay == OV_CONFIRM) { confirm_layout(); return; }
  switch (screen) {
    case SCR_HOME: home_layout(); break;
    case SCR_SYSTEM: system_layout(); break;
    default: break;
  }
  nav_layout();
}

static void redraw(void)
{
  bool full = drawn_screen != (int)screen || drawn_overlay != (int)overlay || drawn_fs != (int)fullscreen;
  if (full) {
    invalidate();
    drawn_screen = screen; drawn_overlay = overlay; drawn_fs = fullscreen;
    if (fullscreen != FS_NONE) fullscreen_draw();
    else if (overlay == OV_CONFIRM) confirm_static();
    else {
      header_static();
      gfx_fill(0, BAR_H + 1, LCD_WIDTH, LCD_HEIGHT - BAR_H - 1, C_BG);
      sky_seq_seen = L.sky_seq - 1;
      faults_seq_seen = L.faults_seq - 1;
    }
  } else if (fullscreen == FS_NONE && overlay == OV_NONE) {
    // layout changed on the same screen (e.g. READY -> LOGGING): repaint the content area
    gfx_fill(0, BAR_H + 1, LCD_WIDTH, NAV_Y - BAR_H - 1, C_BG);
    invalidate();
    sky_seq_seen = L.sky_seq - 1;
    faults_seq_seen = L.faults_seq - 1;
  }
  build_layout();
  int fb = -1;
  for (int i = 0; i < nbuttons; i++) draw_button(&buttons[i], false, i == focus);
  (void)fb;
  pressed = -1;
}

void ui_show(screen_t s)
{
  if (s != screen) proto_send_screen(SCREEN_NAMES[s]);
  screen = s;
  overlay = OV_NONE;
  layout_key = 0xFFFFFFFF;
  drawn_screen = -1;
  focus = -1;
}

screen_t ui_screen(void) { return screen; }

void ui_init(void)
{
  proto_init();
  power_init();
  last_input_ms = millis();
  fullscreen = FS_BOOT;
  screen = SCR_HOME;
  pinned = false;
  drawn_fs = -1;
}

static int hit(int x, int y)
{
  for (int i = 0; i < nbuttons; i++) {
    const button_t * b = &buttons[i];
    if (x >= b->x && x < b->x + b->w && y >= b->y && y < b->y + b->h) return i;
  }
  return -1;
}

static void on_button(uint8_t id)
{
  if (id >= B_TAB0 && id <= B_TAB_LAST) { ui_show((screen_t)(id - B_TAB0)); return; }
  switch (id) {
    case B_PIN: pinned = !pinned; layout_key = 0xFFFFFFFF; break;
    case B_START: pending_cmd_id = proto_send_cmd("start"); break;
    case B_STOP: ask("Stop logging and unmount?", L.session, B_STOP); break;
    case B_SHUTDOWN: ask("Shut the logger down?", "wait 20 s before removing power", B_SHUTDOWN); break;
    case B_CALIBRATE: ui_request_calibration = true; break;
    case B_YES:
      overlay = OV_NONE;
      pending_cmd_id = proto_send_cmd(confirm_action == B_STOP ? "stop" : "shutdown");
      break;
    case B_CANCEL: overlay = OV_NONE; break;
  }
  layout_key = 0xFFFFFFFF;
}

// the control the encoder button activates on the current screen
static int encoder_target(void)
{
  if (overlay == OV_CONFIRM) return focus >= 0 ? focus : 1;
  for (int i = 0; i < nbuttons; i++)
    if (buttons[i].id == B_START || buttons[i].id == B_STOP) return i;
  return -1;
}

static void first_fault_check(void)
{
  // a FAULT-class code not in the previous list -> jump to FAULTS, unpin, flag for power
  if (L.faults_seq == faults_seq_seen && nfault_codes_seen >= 0) return;
  bool new_code = false;
  for (int i = 0; i < L.faults.n; i++) {
    if (strcmp(L.faults.f[i].cls, "FAULT")) continue;
    bool seen = false;
    for (int k = 0; k < nfault_codes_seen; k++) if (!strcmp(fault_codes_seen[k], L.faults.f[i].code)) seen = true;
    if (!seen) new_code = true;
  }
  int n = 0;
  for (int i = 0; i < L.faults.n && n < MAX_FAULTS; i++)
    if (!strcmp(L.faults.f[i].cls, "FAULT")) snprintf(fault_codes_seen[n++], 5, "%s", L.faults.f[i].code);
  bool first = nfault_codes_seen < 0;
  nfault_codes_seen = n;
  if (new_code && !first) { new_fault_flag = true; if (fullscreen == FS_NONE) { screen = SCR_FAULTS; pinned = false; overlay = OV_NONE; layout_key = 0xFFFFFFFF; drawn_screen = -1; last_input_ms = millis(); } }
}

void ui_step(bool down, int x, int y, int enc_delta, bool enc_btn)
{
  uint32_t now = millis();

  // ---- model updates
  bool state_changed = false;
  if (L.status_seq != status_seq_seen) {
    status_seq_seen = L.status_seq;
    if (strcmp(L.state, last_state)) { state_changed = true; snprintf(last_state, sizeof(last_state), "%s", L.state); }
  }
  if (L.faults_seq != faults_seq_seen || nfault_codes_seen < 0) {
    int keep = faults_seq_seen;
    first_fault_check();
    faults_seq_seen = keep;  // faults_dynamic still needs to see the change
  }
  if (L.hello_seq != hello_seq_seen) { hello_seq_seen = L.hello_seq; invalidate(); layout_key = 0xFFFFFFFF; }
  if (L.ack.seq != ack_seq_seen) {
    ack_seq_seen = L.ack.seq;
    if (L.ack.id == pending_cmd_id && !L.ack.ok) show_toast(L.ack.msg);
  }

  // ---- full-screen modes
  fullscreen_t fs = FS_NONE;
  bool link_lost = false;
  if (!L.link && L.status_seq == 0) fs = FS_BOOT;
  else if (!L.link) { fs = FS_NOLINK; }
  else if (!strcmp(L.state, "STOPPING")) fs = FS_SAVING;
  else if (!strcmp(L.state, "INIT")) fs = FS_BOOT;
  if (fs != fullscreen) { if (fs == FS_NOLINK) link_lost = true; fullscreen = fs; layout_key = 0xFFFFFFFF; drawn_fs = -1; }

  // ---- input (touch + encoder), swallowed while asleep or locked
  bool asleep = power_mode() == PW_ASLEEP;
  bool input = false;
  static bool was_down, was_btn;
  static int last_x, last_y;
  static uint32_t btn_down_at;
  bool btn_press = enc_btn && !was_btn, btn_release = !enc_btn && was_btn;
  if (enc_btn && !was_btn) btn_down_at = now;
  bool long_press = btn_release && now - btn_down_at >= 1000;
  bool short_press = btn_release && now - btn_down_at < 1000;
  (void)btn_press;
  if ((down && !was_down) || enc_delta || btn_release) input = true;
  if (input) {
    last_input_ms = now;
    bool blocked = asleep || L.locked || fullscreen == FS_SAVING;
    power_activity();
    if (blocked) {
      if (L.locked && !asleep && fullscreen == FS_NONE) show_toast("LOCKED \x81 turn the key to operate");
      // swallow: do not act on the waking input
      was_down = down; was_btn = enc_btn;
      if (asleep) power_just_woke();  // repaint happens through the woke flag below in the next step
      return;
    }
  }
  if (power_just_woke()) { drawn_screen = -1; layout_key = 0xFFFFFFFF; }

  if (fullscreen == FS_NONE && !L.locked) {
    // encoder: turn = tab (or YES/CANCEL in a dialog), press = activate, long press = PIN
    if (enc_delta) {
      if (overlay == OV_CONFIRM) { focus = (focus + enc_delta) & 1; layout_key = 0xFFFFFFFF; }
      else { int s = ((int)screen + enc_delta) % NSCREENS; if (s < 0) s += NSCREENS; ui_show((screen_t)s); }
    }
    if (long_press && overlay == OV_NONE) { pinned = !pinned; layout_key = 0xFFFFFFFF; }
    else if (short_press) {
      int t = encoder_target();
      if (t >= 0 && buttons[t].enabled) { beep(30); on_button(buttons[t].id); }
    }
  }

  // ---- housekeeping
  if (!pinned && screen != SCR_HOME && overlay == OV_NONE && now - last_input_ms > AUTO_HOME_MS) ui_show(SCR_HOME);
  if (overlay == OV_CONFIRM && confirm_action == B_STOP && !logging()) overlay = OV_NONE;
  power_tick(logging(), L.locked, state_changed, new_fault_flag, link_lost);
  new_fault_flag = false;
  if (power_mode() == PW_ASLEEP) { was_down = down; was_btn = enc_btn; return; }  // nothing to draw

  uint32_t k = make_key();
  if (k != layout_key && pressed < 0) { layout_key = k; redraw(); }

  // ---- touch on buttons
  if (down) {
    last_x = x; last_y = y;
    if (!was_down) {
      int h = hit(x, y);
      if (h >= 0 && buttons[h].enabled) { pressed = h; draw_button(&buttons[h], true, false); beep(30); }
    }
  } else if (was_down && pressed >= 0) {
    button_t b = buttons[pressed];
    bool inside = hit(last_x, last_y) == pressed;
    draw_button(&buttons[pressed], false, false);
    pressed = -1;
    if (inside) on_button(b.id);
    layout_key = 0xFFFFFFFF;
  }
  was_down = down; was_btn = enc_btn;

  // ---- dynamic content
  if (fullscreen != FS_NONE) { fullscreen_dynamic(); return; }
  if (overlay == OV_CONFIRM) return;
  header_dynamic();
  band_draw();
  switch (screen) {
    case SCR_HOME: home_dynamic(); break;
    case SCR_TIME: time_dynamic(); break;
    case SCR_GPS: gps_dynamic(); break;
    case SCR_SKY: sky_dynamic(); break;
    case SCR_ENV: env_dynamic(); break;
    case SCR_MOTION: motion_dynamic(); break;
    case SCR_USB: usb_dynamic(); break;
    case SCR_FAULTS: faults_dynamic(); break;
    case SCR_SYSTEM: system_dynamic(); break;
  }
  // toast
  if (toast[0] && now < toast_until) {
    if (!toast_drawn) {
      toast_drawn = true;
      gfx_round(100, 96, 280, 30, 6, C_ACCENT, C_BG);
      gfx_text_box(&font_small, 104, 96, 272, 30, ALIGN_CENTER, toast, C_BLACK, C_ACCENT);
    }
  } else if (toast[0]) {
    toast[0] = 0;
    drawn_screen = -1; layout_key = 0xFFFFFFFF;  // repaint underneath
  }
}
