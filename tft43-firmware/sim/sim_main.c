// Drives the real UI with a scripted logger stream (the messages in TFT_PROTOCOL.md), checks
// what the panel sends back and what it does to the backlight / panel, and writes a PPM
// screenshot per screen and state. Exit code = number of failed checks.
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "board.h"
#include "proto.h"
#include "power.h"
#include "ui.h"

extern uint32_t sim_ms;
extern char sim_tx[];
extern int sim_txn;
extern int sim_backlight, sim_enc_delta;
extern bool sim_lcd_asleep, sim_enc_btn;
void sim_rx(const char * s);
void sim_save_ppm(const char * path);

static int failures;
static const char * outdir;
static bool touch_down; static int touch_x, touch_y;

static void step(void) { ui_step(touch_down, touch_x, touch_y, 0, sim_enc_btn); }

// The Pi sends `status` at 2 Hz whatever else happens; run() reproduces that so the link stays
// up during long waits. Tests change what it sends with set_status().
static char cur_status[1024];
static uint32_t last_status_fed;
static void set_status(const char * s) { snprintf(cur_status, sizeof(cur_status), "%s", s); }

static void run(int ms)  // advance time in 10 ms steps
{
  for (int t = 0; t < ms; t += 10) {
    sim_ms += 10;
    if (cur_status[0] && sim_ms - last_status_fed >= 500) { last_status_fed = sim_ms; sim_rx(cur_status); sim_rx("\n"); }
    proto_poll();
    step();
  }
}

static void shot(const char * name)
{
  char p[256];
  snprintf(p, sizeof(p), "%s/%s.ppm", outdir, name);
  sim_save_ppm(p);
}

static void rx(const char * line)
{
  if (!strncmp(line, "{\"t\":\"status\"", 13)) { set_status(line); last_status_fed = sim_ms; }
  sim_rx(line); sim_rx("\n"); run(20);
}
static void silence(int ms) { cur_status[0] = 0; run(ms); }

static void expect(int cond, const char * what)
{
  printf("%s %s\n", cond ? "ok:  " : "FAIL:", what);
  if (!cond) failures++;
}

static void expect_sent(const char * frag, const char * what)
{
  bool ok = strstr(sim_tx, frag) != 0;
  if (!ok) printf("      sent so far: %s\n", sim_tx);
  expect(ok, what);
  sim_txn = 0; sim_tx[0] = 0;
}

static void expect_not_sent(const char * frag, const char * what)
{
  expect(strstr(sim_tx, frag) == 0, what);
  sim_txn = 0; sim_tx[0] = 0;
}

static void tap(int x, int y)
{
  touch_down = true; touch_x = x; touch_y = y; step();
  sim_ms += 80; step();
  touch_down = false; step();
  run(30);
}

// tab centre x, same proportional layout as ui.c nav_layout()
static int tab_x(int tab)
{
  const char * names[] = {"HOME", "TIME", "GPS", "SKY", "ENV", "MOTION", "USB", "FAULTS", "SYSTEM"};
  int units = 0, acc = 0;
  for (int i = 0; i < NSCREENS; i++) units += (int)strlen(names[i]) + 1;
  for (int i = 0; i < tab; i++) acc += (int)strlen(names[i]) + 1;
  int u = (int)strlen(names[tab]) + 1;
  return (acc * LCD_WIDTH / units + (acc + u) * LCD_WIDTH / units) / 2;
}

static void turn(int d) { ui_step(false, 0, 0, d, false); run(20); }
static void press(int ms) { sim_enc_btn = true; step(); sim_ms += ms; step(); sim_enc_btn = false; step(); run(20); }

// ---- the stream the Pi sends (TFT_PROTOCOL.md examples)
#define HELLO "{\"t\":\"hello\",\"who\":\"envlogger\",\"ver\":\"0.9.4\",\"proto\":1,\"screens\":[\"HOME\",\"TIME\",\"GPS\",\"SKY\",\"ENV\",\"MOTION\",\"USB\",\"FAULTS\",\"SYSTEM\"],\"gps\":true,\"power\":{\"idle_dim_s\":300,\"sleep_s\":60,\"sleep_backlight_pct\":0,\"lock_off_s\":10,\"wake_on_fault\":true}}"
#define ST_READY "{\"t\":\"status\",\"state\":\"READY\",\"utc\":\"21:54:03\",\"date\":\"2026-12-18\",\"tsrc\":\"GPS+PPS\",\"session\":null,\"elapsed\":null,\"imu\":0,\"env\":0,\"peak_g\":null,\"ready\":true,\"reason\":null,\"worst\":\"WARN\",\"nfaults\":1,\"ticker\":\"E43 SBAS NOT APPLIED\",\"hint\":\"press START (or the button) to log\",\"locked\":false}"
#define ST_LOGGING "{\"t\":\"status\",\"state\":\"LOGGING\",\"utc\":\"22:08:06\",\"date\":\"2026-12-18\",\"tsrc\":\"GPS+PPS\",\"session\":\"20261218_2154\",\"elapsed\":\"00:14:03\",\"imu\":84240,\"env\":168,\"peak_g\":1.37,\"ready\":false,\"reason\":null,\"worst\":\"WARN\",\"nfaults\":1,\"ticker\":\"E43 SBAS NOT APPLIED\",\"hint\":\"press STOP to end the session\",\"locked\":%s}"
#define ST_STOPPING "{\"t\":\"status\",\"state\":\"STOPPING\",\"utc\":\"22:08:40\",\"date\":\"2026-12-18\",\"tsrc\":\"GPS+PPS\",\"ready\":false,\"worst\":null,\"nfaults\":0,\"ticker\":\"\",\"hint\":\"saving - do not remove the stick\",\"locked\":false}"
#define ST_SAFE "{\"t\":\"status\",\"state\":\"SAFE_REMOVE\",\"utc\":\"22:08:44\",\"date\":\"2026-12-18\",\"tsrc\":\"GPS+PPS\",\"ready\":true,\"worst\":null,\"nfaults\":0,\"ticker\":\"\",\"hint\":\"stick unmounted - insert to continue\",\"locked\":false}"
#define ST_ERROR "{\"t\":\"status\",\"state\":\"ERROR\",\"utc\":\"22:10:00\",\"date\":\"2026-12-18\",\"tsrc\":\"RTC\",\"ready\":false,\"reason\":\"E10 NO USB STICK\",\"worst\":\"FAULT\",\"nfaults\":3,\"ticker\":\"E43 SBAS NOT APPLIED  E30 CLOCK NOT SET\",\"hint\":\"check USB stick\",\"locked\":false}"
#define TIME_ "{\"t\":\"time\",\"utc\":\"21:54:03\",\"local\":\"21:54:03 GMT\",\"date\":\"2026-12-18\",\"src\":\"GPS+PPS\",\"offset\":\"+3 \xC2\xB5s\",\"rtc\":\"present\",\"pps\":\"pulsing\",\"gps_synced\":true}"
#define GPS_ "{\"t\":\"gps\",\"fix\":\"3D\",\"used\":11,\"seen\":19,\"hdop\":\"0.8\",\"qual\":\"DGPS\",\"lat\":\"53.84912\",\"lon\":\"-1.83471\",\"alt\":\"142 m\",\"spd\":\"0.1 kn\",\"trk\":\"\xE2\x80\x94\",\"sbas\":true,\"gpsd\":true}"
#define SKY_ "{\"t\":\"sky\",\"used\":11,\"seen\":19,\"fix\":\"3D\",\"sats\":[[\"G\",12,215,44,47,1],[\"G\",25,60,70,45,1],[\"G\",29,300,25,38,1],[\"G\",5,40,35,41,1],[\"G\",7,320,60,44,1],[\"G\",2,120,12,29,0],[\"G\",31,10,5,18,0],[\"E\",7,160,55,39,1],[\"E\",13,250,30,36,1],[\"E\",26,20,48,40,1],[\"E\",3,330,15,24,0],[\"E\",21,230,8,22,0],[\"R\",4,90,60,42,1],[\"R\",18,200,40,37,1],[\"R\",9,280,18,30,0],[\"R\",11,60,10,25,0],[\"S\",123,180,28,35,1],[\"S\",136,150,25,33,0],[\"J\",1,100,8,20,0],[\"G\",14,null,null,0,0]]}"
#define ENV_ "{\"t\":\"env\",\"air\":\"21.4 \xC2\xB0""C\",\"rh\":\"47 %\",\"probes\":[\"21.62 \xC2\xB0""C\",\"21.58 \xC2\xB0""C\"],\"imu\":\"24.1 \xC2\xB0""C\"}"
#define MOTION_ "{\"t\":\"motion\",\"peak\":\"1.02 g\",\"rms\":\"0.998 g\",\"ax\":\"+0.01\",\"ay\":\"-0.02\",\"az\":\"+1.00\",\"gyro\":\"1 dps\",\"shock\":\"2.3 g, 40 s ago\"}"
#define USB_ "{\"t\":\"usb\",\"mounted\":true,\"pct\":37.2,\"total\":\"29.1 GB\",\"used\":\"10.8 GB\",\"free\":\"18.3 GB\",\"left\":\"~212 h left\",\"session\":\"18 MB\"}"
#define FAULTS_WARN "{\"t\":\"faults\",\"blocking\":false,\"list\":[[\"E43\",\"WARN\",\"SBAS NOT APPLIED\",\"\"]]}"
#define FAULTS_E10 "{\"t\":\"faults\",\"blocking\":true,\"list\":[[\"E10\",\"FAULT\",\"NO USB STICK\",\"check USB stick\"],[\"E43\",\"WARN\",\"SBAS NOT APPLIED\",\"\"],[\"E30\",\"WARN\",\"CLOCK NOT SET\",\"set clock (web) or wait for GPS\"]]}"
#define SYSTEM_ "{\"t\":\"system\",\"ver\":\"0.9.4\",\"ip\":\"192.168.7.1\",\"up\":\"3h12\",\"cpu\":\"52 \xC2\xB0""C\",\"throttled\":\"\xE2\x80\x94\",\"sd_free\":\"24.1 GB\",\"web\":true,\"gpsd\":true,\"state\":\"READY\",\"host\":\"envlogger\"}"

static void snapshot(const char * status)
{
  rx(status); rx(TIME_); rx(GPS_); rx(SKY_); rx(ENV_); rx(MOTION_); rx(USB_); rx(FAULTS_WARN); rx(SYSTEM_);
}


int main(int argc, char ** argv)
{
  outdir = argc > 1 ? argv[1] : ".";
  ui_init();
  run(50);
  expect_sent("\"t\":\"hello\"", "panel sends hello at boot");
  shot("00_boot");

  // ---- link comes up
  rx(HELLO);
  expect_sent("\"t\":\"hello\"", "panel answers the Pi's hello");
  expect(L.pi_proto == 1 && L.power.lock_off_s == 10, "hello parsed (proto, power policy)");
  snapshot(ST_READY);
  run(100);
  expect(L.link && ui_screen() == SCR_HOME, "HOME shown once status arrives");
  expect(!strcmp(L.gps.trk, "\x81") && !strcmp(L.time.offset, "+3 \x80s"), "UTF-8 symbols folded to font glyphs");
  expect(L.sky.n == 20 && L.sky.sat[19].az == -1, "sky parsed incl. null az/el");
  shot("01_home_ready");
  run(3500);
  expect_sent("\"t\":\"ping\"", "ping every 3 s");

  // ---- every tab
  const char * names[] = {"HOME", "TIME", "GPS", "SKY", "ENV", "MOTION", "USB", "FAULTS", "SYSTEM"};
  for (int i = 1; i < NSCREENS; i++) {
    tap(tab_x(i), LCD_HEIGHT - 15);
    run(100);
    char n[32]; snprintf(n, sizeof(n), "%02d_%s", 1 + i, names[i]);
    shot(n);
    expect(ui_screen() == (screen_t)i, n);
  }
  expect_sent("\"t\":\"screen\",\"name\":\"SYSTEM\"", "screen changes reported");

  // ---- encoder: turn = tab, long press = PIN, auto-home
  turn(1); expect(ui_screen() == SCR_HOME, "encoder wraps SYSTEM -> HOME");
  turn(-1); expect(ui_screen() == SCR_SYSTEM, "encoder turns back to SYSTEM");
  turn(-3); expect(ui_screen() == SCR_MOTION, "encoder -3 -> MOTION");
  run(31000);
  expect(ui_screen() == SCR_HOME, "auto-home after 30 s");
  turn(1); press(1200); run(31000);
  expect(ui_screen() == SCR_TIME, "long press pins the screen");
  shot("10_time_pinned");
  press(1200); run(31000);
  expect(ui_screen() == SCR_HOME, "unpinned -> auto-home again");

  // ---- START via touch, ack, LOGGING
  tap(100, 26 + 6 + 108 + 20);
  expect_sent("\"cmd\":\"start\"", "touch START sends cmd start");
  rx("{\"t\":\"ack\",\"id\":1,\"ok\":true,\"msg\":\"started\"}");
  char st[1024]; snprintf(st, sizeof(st), ST_LOGGING, "false");
  rx(st); run(100);
  shot("11_home_logging");
  expect(!strcmp(L.state, "LOGGING"), "LOGGING shown");

  // ---- STOP needs a confirm; cancel first, then via the encoder
  tap(100, 26 + 6 + 92 + 20);
  expect_not_sent("\"cmd\":\"stop\"", "STOP alone sends nothing (confirm dialog)");
  shot("12_stop_confirm");
  tap(300, 150);  // CANCEL
  run(50); expect_not_sent("\"cmd\":\"stop\"", "CANCEL sends nothing");
  press(100);     // encoder press on HOME = STOP -> dialog, focus on CANCEL
  turn(1);        // move focus to YES
  press(100);
  expect_sent("\"cmd\":\"stop\"", "encoder: press, turn to YES, press -> cmd stop");
  rx("{\"t\":\"ack\",\"id\":2,\"ok\":true,\"msg\":\"stopped\"}");
  rx(ST_STOPPING); run(100);
  shot("13_saving");
  tap(100, 100); run(50);
  expect_not_sent("\"cmd\"", "SAVING ignores touches");
  rx(ST_SAFE); run(100);
  shot("14_safe_remove");

  // ---- a refused command shows the message
  tap(100, 26 + 6 + 108 + 20);
  expect_sent("\"cmd\":\"start\"", "START from SAFE_REMOVE asks the Pi");
  rx("{\"t\":\"ack\",\"id\":3,\"ok\":false,\"msg\":\"E10 NO USB STICK\"}"); run(100);
  shot("15_toast_refused");

  // ---- a new FAULT jumps to FAULTS; HOME becomes the fault card
  rx(FAULTS_E10); rx(ST_ERROR); run(100);
  expect(ui_screen() == SCR_FAULTS, "new FAULT jumps to FAULTS");
  shot("16_faults");
  tap(tab_x(0), LCD_HEIGHT - 15); run(100);
  shot("17_home_fault");
  tap(100, 26 + 24 + 6 + 108 + 20); run(50);
  expect_not_sent("\"cmd\":\"start\"", "START disabled while a FAULT blocks");

  // ---- LOCK: countdown then fully dark; touch = peek, no commands; UNLOCK = on at once
  rx(FAULTS_WARN); snprintf(st, sizeof(st), ST_LOGGING, "true"); rx(st); run(100);
  expect(L.locked && power_countdown_left() > 0, "LOCK starts the countdown");
  shot("18_lock_countdown");
  run(11000);
  expect(power_mode() == PW_ASLEEP && sim_backlight == 0 && sim_lcd_asleep, "after lock_off_s: backlight 0, panel asleep");
  expect_sent("\"mode\":\"low\"", "power low reported");
  tap(100, 26 + 6 + 92 + 20);
  expect(power_mode() == PW_COUNTDOWN && !sim_lcd_asleep, "touch while locked = peek (wakes)");
  run(200);
  expect_not_sent("\"cmd\"", "the waking touch is swallowed, no command");
  shot("19_locked_peek");
  run(11000);
  expect(power_mode() == PW_ASLEEP, "peek times out, dark again");
  snprintf(st, sizeof(st), ST_LOGGING, "false"); rx(st); run(50);
  expect(power_mode() == PW_FULL && sim_backlight == 100 && !sim_lcd_asleep, "UNLOCK: screen on immediately");
  expect_sent("\"mode\":\"full\"", "power full reported on wake");

  // ---- LOGGING sleep after 60 s idle; state change wakes it
  run(61000);
  expect(power_mode() == PW_ASLEEP, "LOGGING: asleep after sleep_s without input");
  rx(ST_STOPPING); run(100);
  expect(power_mode() == PW_FULL && !strcmp(L.state, "STOPPING"), "leaving LOGGING wakes the panel");
  rx(ST_SAFE); run(100);

  // ---- idle dim (not logging)
  run(301000);
  expect(power_mode() == PW_DIM && sim_backlight == 30, "idle: dimmed after idle_dim_s");
  tap(300, 100); run(50);
  expect(power_mode() == PW_FULL, "touch restores full brightness");

  // ---- garbage and long lines are ignored, link survives
  sim_rx("\xff\xfe not json\n{\"t\":\"status\",\"state\":\n"); 
  char longline[2000]; memset(longline, 'x', sizeof(longline) - 1); longline[sizeof(longline) - 1] = 0; rx(longline);
  rx("{\"t\":\"wibble\",\"x\":[1,2,{\"a\":null}]}");
  rx(ST_SAFE); run(50);
  expect(L.link && !strcmp(L.state, "SAFE_REMOVE"), "junk lines ignored, next status parsed");

  // ---- link lost
  silence(6000);
  expect(!L.link, "no status for 5 s -> link down");
  shot("20_nolink");
  rx(ST_READY); run(100);
  expect(L.link && ui_screen() == SCR_HOME, "link back -> HOME");

  // ---- SYSTEM shutdown needs confirm
  tap(tab_x(8), LCD_HEIGHT - 15); run(50);
  tap(330 + 60, 26 + 6 + 110 + 20); run(50);
  shot("21_shutdown_confirm");
  tap(100, 150);  // YES
  expect_sent("\"cmd\":\"shutdown\"", "SHUTDOWN confirmed -> cmd shutdown");

  printf("\n%d failure(s)\n", failures);
  return failures;
}
