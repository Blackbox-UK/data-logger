// envlogger link: newline-delimited JSON over USART2. A deliberately small JSON reader - the
// Pi sends flat objects whose values are strings, numbers, booleans, null, one nested object
// (hello.power) and arrays of scalars or of small arrays (sky.sats, faults.list, env.probes).
// Unknown keys and types are skipped by contract, so the reader only has to be *correct* for
// what it understands and *tolerant* of everything else.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "board.h"
#include "hw.h"
#include "uart.h"
#include "proto.h"

logger_t L;

#ifndef FW_VERSION
#define FW_VERSION "dev"
#endif

// ---------------------------------------------------------------- UTF-8 folding
// Same table as tools/gen_fonts.py EXTRA: byte 0x7F + index
static const char * const EXTRA[] = {"\xC2\xB0" /*°*/, "\xC2\xB5" /*µ*/, "\xE2\x80\x94" /*—*/,
                                     "\xC2\xB7" /*·*/, "\xE2\x97\x8F" /*●*/, "\xE2\x96\xBA" /*►*/,
                                     "\xE2\x89\x88" /*≈*/, "\xE2\x86\x92" /*→*/};

void proto_fold_utf8(char * s)
{
  char * w = s;
  while (*s) {
    unsigned char c = (unsigned char)*s;
    if (c < 0x80) { *w++ = *s++; continue; }
    bool done = false;
    for (unsigned i = 0; i < sizeof(EXTRA) / sizeof(EXTRA[0]); i++) {
      size_t n = strlen(EXTRA[i]);
      if (!strncmp(s, EXTRA[i], n)) { *w++ = (char)(0x7F + i); s += n; done = true; break; }
    }
    if (done) continue;
    // any other multibyte sequence becomes '?'
    *w++ = '?';
    s++;
    while ((*s & 0xC0) == 0x80) s++;
  }
  *w = 0;
}

// ---------------------------------------------------------------- tiny JSON reader
// A cursor over the line. Values are consumed with the v_* helpers; anything not wanted is
// skipped with skip_value(). Strings are unescaped in place into the caller's buffer.
typedef struct { const char * p; } jr_t;

static void ws(jr_t * j) { while (*j->p == ' ' || *j->p == '\t') j->p++; }

static bool skip_value(jr_t * j);

static bool skip_string(jr_t * j)
{
  if (*j->p != '"') return false;
  j->p++;
  while (*j->p && *j->p != '"') { if (*j->p == '\\' && j->p[1]) j->p++; j->p++; }
  if (*j->p != '"') return false;
  j->p++;
  return true;
}

static bool skip_value(jr_t * j)
{
  ws(j);
  char c = *j->p;
  if (c == '"') return skip_string(j);
  if (c == '{' || c == '[') {
    char close = c == '{' ? '}' : ']';
    j->p++;
    ws(j);
    if (*j->p == close) { j->p++; return true; }
    for (;;) {
      if (c == '{') { if (!skip_string(j)) return false; ws(j); if (*j->p++ != ':') return false; }
      if (!skip_value(j)) return false;
      ws(j);
      if (*j->p == ',') { j->p++; ws(j); continue; }
      if (*j->p == close) { j->p++; return true; }
      return false;
    }
  }
  // number / true / false / null
  const char * s = j->p;
  while (*j->p && *j->p != ',' && *j->p != '}' && *j->p != ']' && *j->p != ' ') j->p++;
  return j->p > s;
}

// Read a string value into out (max n-1 chars), unescaping \" \\ \/ \n and \uXXXX (ASCII only).
// "null" yields an empty string and returns true.
static bool v_str(jr_t * j, char * out, int n)
{
  ws(j);
  if (!strncmp(j->p, "null", 4)) { j->p += 4; out[0] = 0; return true; }
  if (*j->p != '"') { out[0] = 0; return skip_value(j); }
  j->p++;
  int i = 0;
  while (*j->p && *j->p != '"') {
    char c = *j->p++;
    if (c == '\\') {
      char e = *j->p++;
      if (e == 'n') c = ' ';
      else if (e == 'u') {
        unsigned v = 0;
        for (int k = 0; k < 4 && *j->p; k++) { char h = *j->p++; v = v * 16 + (h <= '9' ? h - '0' : (h | 32) - 'a' + 10); }
        c = v < 0x80 ? (char)v : '?';
      } else c = e;
    }
    if (i < n - 1) out[i++] = c;
  }
  out[i] = 0;
  if (*j->p == '"') j->p++;
  proto_fold_utf8(out);
  return true;
}

static bool v_bool(jr_t * j, bool * out)
{
  ws(j);
  if (!strncmp(j->p, "true", 4)) { j->p += 4; *out = true; return true; }
  if (!strncmp(j->p, "false", 5)) { j->p += 5; *out = false; return true; }
  return skip_value(j);
}

// Number as a long, with `scale` decimal digits kept (scale 1 -> tenths). null -> 0.
static bool v_num(jr_t * j, long * out, int scale)
{
  ws(j);
  if (!strncmp(j->p, "null", 4)) { j->p += 4; *out = 0; return true; }
  const char * s = j->p;
  char * end;
  double d = strtod(s, &end);
  if (end == s) { *out = 0; return skip_value(j); }
  j->p = end;
  for (int i = 0; i < scale; i++) d *= 10;
  *out = (long)(d < 0 ? d - 0.5 : d + 0.5);
  return true;
}

static bool v_int(jr_t * j, int * out) { long l; bool r = v_num(j, &l, 0); *out = (int)l; return r; }

// Iterate an object: calls fn(key, reader) for each member; fn must consume the value.
typedef void (*member_fn)(const char * key, jr_t * j, void * ctx);
static bool each_member(jr_t * j, member_fn fn, void * ctx)
{
  ws(j);
  if (*j->p != '{') return false;
  j->p++;
  ws(j);
  if (*j->p == '}') { j->p++; return true; }
  for (;;) {
    char key[24];
    ws(j);
    if (*j->p != '"') return false;
    // keys are plain ASCII; read without unescaping
    j->p++;
    int i = 0;
    while (*j->p && *j->p != '"') { if (i < (int)sizeof(key) - 1) key[i++] = *j->p; j->p++; }
    key[i] = 0;
    if (*j->p++ != '"') return false;
    ws(j);
    if (*j->p++ != ':') return false;
    const char * before = j->p;
    fn(key, j, ctx);
    if (j->p == before && !skip_value(j)) return false;  // fn did not consume it
    ws(j);
    if (*j->p == ',') { j->p++; continue; }
    if (*j->p == '}') { j->p++; return true; }
    return false;
  }
}

// Iterate an array: fn(index, reader) per element, must consume the value.
typedef void (*elem_fn)(int idx, jr_t * j, void * ctx);
static bool each_elem(jr_t * j, elem_fn fn, void * ctx)
{
  ws(j);
  if (*j->p != '[') return false;
  j->p++;
  ws(j);
  if (*j->p == ']') { j->p++; return true; }
  for (int i = 0;; i++) {
    const char * before = j->p;
    fn(i, j, ctx);
    if (j->p == before && !skip_value(j)) return false;
    ws(j);
    if (*j->p == ',') { j->p++; continue; }
    if (*j->p == ']') { j->p++; return true; }
    return false;
  }
}

#define S(field) v_str(j, L.field, sizeof(L.field))
#define KEY(k) (!strcmp(key, k))

// ---------------------------------------------------------------- message handlers
static void m_power(const char * key, jr_t * j, void * ctx)
{
  if (KEY("idle_dim_s")) v_int(j, &L.power.idle_dim_s);
  else if (KEY("sleep_s")) v_int(j, &L.power.sleep_s);
  else if (KEY("sleep_backlight_pct")) v_int(j, &L.power.sleep_backlight_pct);
  else if (KEY("lock_off_s")) v_int(j, &L.power.lock_off_s);
  else if (KEY("wake_on_fault")) v_bool(j, &L.power.wake_on_fault);
}

static void m_hello(const char * key, jr_t * j, void * ctx)
{
  if (KEY("ver")) S(pi_ver);
  else if (KEY("proto")) v_int(j, &L.pi_proto);
  else if (KEY("gps")) v_bool(j, &L.gps_fitted);
  else if (KEY("power")) each_member(j, m_power, 0);
}

static void m_status(const char * key, jr_t * j, void * ctx)
{
  if (KEY("state")) S(state);
  else if (KEY("utc")) S(utc);
  else if (KEY("date")) S(date);
  else if (KEY("tsrc")) S(tsrc);
  else if (KEY("session")) S(session);
  else if (KEY("elapsed")) S(elapsed);
  else if (KEY("imu")) v_num(j, &L.imu_rows, 0);
  else if (KEY("env")) v_num(j, &L.env_rows, 0);
  else if (KEY("peak_g")) { long v; v_num(j, &v, 2); if (v > 0 && v < 100000) snprintf(L.peak_g, sizeof(L.peak_g), "%ld.%02ld g", v / 100, v % 100); else L.peak_g[0] = 0; }
  else if (KEY("ready")) v_bool(j, &L.ready);
  else if (KEY("locked")) v_bool(j, &L.locked);
  else if (KEY("reason")) S(reason);
  else if (KEY("worst")) S(worst);
  else if (KEY("nfaults")) v_int(j, &L.nfaults);
  else if (KEY("ticker")) S(ticker);
  else if (KEY("hint")) S(hint);
}

static void m_time(const char * key, jr_t * j, void * ctx)
{
  if (KEY("utc")) S(time.utc);
  else if (KEY("local")) S(time.local);
  else if (KEY("date")) S(time.date);
  else if (KEY("src")) S(time.src);
  else if (KEY("offset")) S(time.offset);
  else if (KEY("rtc")) S(time.rtc);
  else if (KEY("pps")) S(time.pps);
  else if (KEY("gps_synced")) v_bool(j, &L.time.gps_synced);
}

static void m_gps(const char * key, jr_t * j, void * ctx)
{
  if (KEY("fix")) S(gps.fix);
  else if (KEY("used")) v_int(j, &L.gps.used);
  else if (KEY("seen")) v_int(j, &L.gps.seen);
  else if (KEY("hdop")) S(gps.hdop);
  else if (KEY("qual")) S(gps.qual);
  else if (KEY("lat")) S(gps.lat);
  else if (KEY("lon")) S(gps.lon);
  else if (KEY("alt")) S(gps.alt);
  else if (KEY("spd")) S(gps.spd);
  else if (KEY("trk")) S(gps.trk);
  else if (KEY("sbas")) v_bool(j, &L.gps.sbas);
  else if (KEY("gpsd")) v_bool(j, &L.gps.gpsd);
}

// sats[i] = [gnss, prn, az, el, cn0, used]
static void sat_field(int idx, jr_t * j, void * ctx)
{
  sat_t * s = ctx;
  long v;
  char g[4];
  switch (idx) {
    case 0: v_str(j, g, sizeof(g)); s->gnss = g[0] ? g[0] : '?'; break;
    case 1: v_num(j, &v, 0); s->prn = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v); break;
    case 2: ws(j); if (!strncmp(j->p, "null", 4)) { j->p += 4; s->az = -1; } else { v_num(j, &v, 0); s->az = (int16_t)v; } break;
    case 3: ws(j); if (!strncmp(j->p, "null", 4)) { j->p += 4; s->el = -1; } else { v_num(j, &v, 0); s->el = (int16_t)v; } break;
    case 4: v_num(j, &v, 0); s->cn0 = (uint8_t)(v < 0 ? 0 : v > 99 ? 99 : v); break;
    case 5: v_num(j, &v, 0); s->used = v != 0; break;
    default: skip_value(j);
  }
}

static void sat_elem(int idx, jr_t * j, void * ctx)
{
  if (idx >= MAX_SATS) { skip_value(j); return; }
  sat_t * s = &L.sky.sat[idx];
  memset(s, 0, sizeof(*s));
  each_elem(j, sat_field, s);
  L.sky.n = idx + 1;
}

static void m_sky(const char * key, jr_t * j, void * ctx)
{
  if (KEY("used")) v_int(j, &L.sky.used);
  else if (KEY("seen")) v_int(j, &L.sky.seen);
  else if (KEY("fix")) S(sky.fix);
  else if (KEY("sats")) { L.sky.n = 0; each_elem(j, sat_elem, 0); }
}

static void probe_elem(int idx, jr_t * j, void * ctx)
{
  if (idx >= MAX_PROBES) { skip_value(j); return; }
  v_str(j, L.env.probe[idx], sizeof(L.env.probe[idx]));
  L.env.nprobes = idx + 1;
}

static void m_env(const char * key, jr_t * j, void * ctx)
{
  L.env.have = true;
  if (KEY("air")) S(env.air);
  else if (KEY("rh")) S(env.rh);
  else if (KEY("imu")) S(env.imu);
  else if (KEY("probes")) { L.env.nprobes = 0; each_elem(j, probe_elem, 0); }
}

static void m_motion(const char * key, jr_t * j, void * ctx)
{
  if (KEY("peak")) { S(motion.peak); L.motion.have = L.motion.peak[0] != 0; }
  else if (KEY("rms")) S(motion.rms);
  else if (KEY("ax")) S(motion.ax);
  else if (KEY("ay")) S(motion.ay);
  else if (KEY("az")) S(motion.az);
  else if (KEY("gyro")) S(motion.gyro);
  else if (KEY("shock")) S(motion.shock);
}

static void m_usb(const char * key, jr_t * j, void * ctx)
{
  if (KEY("mounted")) v_bool(j, &L.usb.mounted);
  else if (KEY("pct")) { long v; v_num(j, &v, 1); L.usb.pct10 = (int)v; }
  else if (KEY("total")) S(usb.total);
  else if (KEY("used")) S(usb.used);
  else if (KEY("free")) S(usb.free);
  else if (KEY("left")) S(usb.left);
  else if (KEY("session")) S(usb.session);
}

// list[i] = [code, class, text, hint]
static void fault_field(int idx, jr_t * j, void * ctx)
{
  fault_t * f = ctx;
  switch (idx) {
    case 0: v_str(j, f->code, sizeof(f->code)); break;
    case 1: v_str(j, f->cls, sizeof(f->cls)); break;
    case 2: v_str(j, f->text, sizeof(f->text)); break;
    case 3: v_str(j, f->hint, sizeof(f->hint)); break;
    default: skip_value(j);
  }
}

static void fault_elem(int idx, jr_t * j, void * ctx)
{
  if (idx >= MAX_FAULTS) { skip_value(j); return; }
  memset(&L.faults.f[idx], 0, sizeof(fault_t));
  each_elem(j, fault_field, &L.faults.f[idx]);
  L.faults.n = idx + 1;
}

static void m_faults(const char * key, jr_t * j, void * ctx)
{
  if (KEY("blocking")) v_bool(j, &L.faults.blocking);
  else if (KEY("list")) { L.faults.n = 0; each_elem(j, fault_elem, 0); }
}

static void m_system(const char * key, jr_t * j, void * ctx)
{
  if (KEY("ver")) S(sys.ver);
  else if (KEY("ip")) S(sys.ip);
  else if (KEY("up")) S(sys.up);
  else if (KEY("cpu")) S(sys.cpu);
  else if (KEY("throttled")) S(sys.throttled);
  else if (KEY("sd_free")) S(sys.sd_free);
  else if (KEY("host")) S(sys.host);
  else if (KEY("web")) v_bool(j, &L.sys.web);
  else if (KEY("gpsd")) v_bool(j, &L.sys.gpsd);
}

static void m_ack(const char * key, jr_t * j, void * ctx)
{
  if (KEY("id")) v_int(j, &L.ack.id);
  else if (KEY("ok")) v_bool(j, &L.ack.ok);
  else if (KEY("msg")) S(ack.msg);
}

// First pass: find "t". Second pass: dispatch. Two passes keep the handlers independent of
// field order, which the contract does not fix.
static void find_type(const char * key, jr_t * j, void * ctx)
{
  if (KEY("t")) v_str(j, (char *)ctx, 12);
}

void proto_handle_line(char * line)
{
  char type[12] = "";
  jr_t j = {line};
  if (!each_member(&j, find_type, type)) return;  // malformed: ignore the line
  jr_t k = {line};
  L.last_rx_ms = millis();
  if (!strcmp(type, "status")) { each_member(&k, m_status, 0); L.status_seq++; L.last_status_ms = millis(); L.link = true; }
  else if (!strcmp(type, "time")) each_member(&k, m_time, 0);
  else if (!strcmp(type, "gps")) each_member(&k, m_gps, 0);
  else if (!strcmp(type, "sky")) { each_member(&k, m_sky, 0); L.sky_seq++; }
  else if (!strcmp(type, "env")) each_member(&k, m_env, 0);
  else if (!strcmp(type, "motion")) each_member(&k, m_motion, 0);
  else if (!strcmp(type, "usb")) each_member(&k, m_usb, 0);
  else if (!strcmp(type, "faults")) { each_member(&k, m_faults, 0); L.faults_seq++; }
  else if (!strcmp(type, "system")) each_member(&k, m_system, 0);
  else if (!strcmp(type, "ack")) { each_member(&k, m_ack, 0); L.ack.seq++; }
  else if (!strcmp(type, "hello")) { each_member(&k, m_hello, 0); L.hello_seq++; proto_send_hello(); }
  // pong and unknown types: nothing to do
}

// ---------------------------------------------------------------- transmit
static int cmd_id;

static void send_line(const char * s) { uart_puts(s); uart_putc('\n'); }

void proto_send_hello(void)
{
  char b[96];
  snprintf(b, sizeof(b), "{\"t\":\"hello\",\"fw\":\"%s\",\"hw\":\"TFT43 V3.0\",\"proto\":%d}", FW_VERSION, PROTO_VERSION);
  send_line(b);
}

void proto_send_ping(void) { send_line("{\"t\":\"ping\"}"); }

int proto_send_cmd(const char * cmd)
{
  if (++cmd_id > 65535) cmd_id = 1;
  char b[64];
  snprintf(b, sizeof(b), "{\"t\":\"cmd\",\"id\":%d,\"cmd\":\"%s\"}", cmd_id, cmd);
  send_line(b);
  return cmd_id;
}

void proto_send_screen(const char * name)
{
  char b[48];
  snprintf(b, sizeof(b), "{\"t\":\"screen\",\"name\":\"%s\"}", name);
  send_line(b);
}

void proto_send_power(bool low)
{
  send_line(low ? "{\"t\":\"power\",\"mode\":\"low\"}" : "{\"t\":\"power\",\"mode\":\"full\"}");
}

// ---------------------------------------------------------------- receive loop
static char rxline[MAX_LINE + 1];
static int rxn;
static bool rx_overflow;
static uint32_t last_ping_ms;

void proto_init(void)
{
  memset(&L, 0, sizeof(L));
  L.power.idle_dim_s = 300;
  L.power.sleep_s = 60;
  L.power.sleep_backlight_pct = 0;
  L.power.lock_off_s = 10;
  L.power.wake_on_fault = true;
  L.gps_fitted = true;
  strcpy(L.state, "INIT");
  rxn = 0;
  rx_overflow = false;
  proto_send_hello();
}

void proto_poll(void)
{
  int c;
  while ((c = uart_getc()) >= 0) {
    if (c == '\n' || c == '\r') {
      if (rxn && !rx_overflow) { rxline[rxn] = 0; proto_handle_line(rxline); }
      rxn = 0;
      rx_overflow = false;
    } else if (rxn < MAX_LINE) {
      rxline[rxn++] = (char)c;
    } else {
      rx_overflow = true;  // too long: discard up to the next newline
    }
  }
  uint32_t now = millis();
  if (now - last_ping_ms >= 3000) { last_ping_ms = now; proto_send_ping(); }
  if (L.link && now - L.last_status_ms > 5000) L.link = false;
}
