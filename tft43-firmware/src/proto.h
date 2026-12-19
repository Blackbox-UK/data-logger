#ifndef PROTO_H
#define PROTO_H
// envlogger <-> TFT43 link, protocol version 1 (data-logger/docs/TFT_PROTOCOL.md).
// The panel renders what it is sent; strings arrive pre-formatted from the Pi.
#include <stdbool.h>
#include <stdint.h>

#define PROTO_VERSION 1
#define MAX_LINE      1536
#define MAX_SATS      32
#define MAX_FAULTS    12
#define MAX_PROBES    4
#define NSCREENS      9

typedef struct { char gnss; uint8_t prn; int16_t az, el; uint8_t cn0; bool used; } sat_t;
typedef struct { char code[5]; char cls[6]; char text[32]; char hint[36]; } fault_t;

typedef struct {
  // link
  bool link;                 // a status has arrived within the last 5 s
  uint32_t last_status_ms, last_rx_ms;
  char pi_ver[16];
  int pi_proto;
  bool gps_fitted;
  struct { int idle_dim_s, sleep_s, sleep_backlight_pct, lock_off_s; bool wake_on_fault; } power;
  uint32_t hello_seq;

  // status (2 Hz)
  char state[12];            // INIT READY LOGGING STOPPING SAFE_REMOVE ERROR SHUTDOWN
  char utc[10], date[12], tsrc[16], session[20], elapsed[10];
  long imu_rows, env_rows;
  char peak_g[10];
  bool ready, locked;
  char reason[40], worst[6], ticker[64], hint[48];
  int nfaults;
  uint32_t status_seq;

  // time
  struct { char utc[10], local[20], date[12], src[16], offset[12], rtc[10], pps[10]; bool gps_synced; } time;
  // gps
  struct { char fix[12]; int used, seen; char hdop[8], qual[10], lat[12], lon[12], alt[10], spd[10], trk[8]; bool sbas, gpsd; } gps;
  // sky
  struct { int used, seen; char fix[12]; int n; sat_t sat[MAX_SATS]; } sky;
  uint32_t sky_seq;
  // env
  struct { char air[12], rh[8], imu[12]; int nprobes; char probe[MAX_PROBES][12]; bool have; } env;
  // motion
  struct { char peak[10], rms[10], ax[8], ay[8], az[8], gyro[10], shock[28]; bool have; } motion;
  // usb
  struct { bool mounted; int pct10; char total[10], used[10], free[10], left[16], session[10]; } usb;
  // faults
  struct { bool blocking; int n; fault_t f[MAX_FAULTS]; } faults;
  uint32_t faults_seq;
  // system
  struct { char ver[16], ip[18], up[10], cpu[10], throttled[12], sd_free[10], host[16]; bool web, gpsd; } sys;

  // last ack for the UI
  struct { uint32_t seq; int id; bool ok; char msg[48]; } ack;
} logger_t;

extern logger_t L;

void proto_init(void);
void proto_poll(void);                    // drain the UART, parse lines, keep link flags current
void proto_send_hello(void);
void proto_send_ping(void);
int  proto_send_cmd(const char * cmd);    // returns the id to match the ack
void proto_send_screen(const char * name);
void proto_send_power(bool low);

// Fold the UTF-8 symbols the Pi uses into the single-byte glyphs in fonts.c (in place).
void proto_fold_utf8(char * s);

// for the simulator / tests: feed one complete received line (no newline)
void proto_handle_line(char * line);

#endif
