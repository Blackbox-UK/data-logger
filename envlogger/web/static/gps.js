// GPS page: polls /api/gps every 2 s, /api/gps/receiver every 30 s. No reloads.
(function () {
  const COLOURS = {GPS: "#16a34a", GLONASS: "#2563eb", Galileo: "#7c3aed", BeiDou: "#db2777", SBAS: "#d97706", QZSS: "#0891b2", other: "#6b7280"};
  const $ = id => document.getElementById(id);
  const fmt = (v, d, unit) => (v === null || v === undefined || v === "") ? "—" : (typeof v === "number" ? v.toFixed(d) : v) + (unit || "");

  function drawSky(sats) {
    const svg = $("sky"); const cx = 160, cy = 160, R = 140;
    let h = "";
    [90, 60, 30, 0].forEach(el => { const r = R * (90 - el) / 90; if (r > 0) h += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#cbd5e1" stroke-width="1"/>`;
      if (el < 90) h += `<text x="${cx + 4}" y="${cy - r + 11}" font-size="9" fill="#94a3b8">${el}°</text>`; });
    h += `<line x1="${cx}" y1="${cy - R}" x2="${cx}" y2="${cy + R}" stroke="#e2e8f0"/><line x1="${cx - R}" y1="${cy}" x2="${cx + R}" y2="${cy}" stroke="#e2e8f0"/>`;
    [["N", cx, 12], ["S", cx, 314], ["E", 310, cy + 4], ["W", 6, cy + 4]].forEach(([t, x, y]) => h += `<text x="${x}" y="${y}" font-size="11" text-anchor="middle" fill="#475569">${t}</text>`);
    sats.forEach(s => { if (s.el === null || s.az === null) return;
      const r = R * (90 - s.el) / 90, a = (s.az - 90) * Math.PI / 180;
      const x = cx + r * Math.cos(a), y = cy + r * Math.sin(a), c = COLOURS[s.constellation] || COLOURS.other;
      h += `<g><circle cx="${x}" cy="${y}" r="8" fill="${s.used ? c : "white"}" stroke="${c}" stroke-width="1.5" opacity="${s.used ? 1 : 0.8}"/>`
         + `<text x="${x}" y="${y + 3}" font-size="7" text-anchor="middle" fill="${s.used ? "white" : c}">${s.svid}</text><title>${s.constellation} ${s.svid} el ${s.el}° az ${s.az}° ${s.snr || 0} dBHz ${s.used ? "used" : "not used"}</title></g>`; });
    svg.innerHTML = h;
  }
  function drawBars(sats, byCon) {
    const order = Object.keys(byCon).sort((a, b) => byCon[b].seen - byCon[a].seen);
    let h = "";
    order.forEach(con => {
      const list = sats.filter(s => s.constellation === con).sort((a, b) => (b.snr || 0) - (a.snr || 0));
      h += `<div class="bargroup"><div class="bartitle"><span style="color:${COLOURS[con] || COLOURS.other}">${con}</span> ${byCon[con].used}/${byCon[con].seen}</div><div class="bars">`;
      list.forEach(s => { const v = s.snr || 0; h += `<div class="bar" title="${con} ${s.svid}: ${v} dBHz"><div class="fill" style="height:${Math.min(100, v * 2)}%;background:${COLOURS[con] || COLOURS.other};opacity:${s.used ? 1 : 0.35}"></div><span>${s.svid}</span></div>`; });
      h += `</div></div>`; });
    $("g-bars").innerHTML = h || '<p class="muted">No satellites reported yet.</p>';
    $("g-legend").innerHTML = order.map(c => `<span><i style="background:${COLOURS[c] || COLOURS.other}"></i>${c}</span>`).join(" ");
  }
  let desiredApplied = false;
  function updateStatus(d) {
    if (d.error) { $("g-receiver").textContent = "daemon unreachable: " + d.error; return; }
    const r = d.receiver || {};
    $("g-receiver").innerHTML = (d.connected && !d.stale ? '<i class="dot ok"></i>' : '<i class="dot err"></i>') + (r.path ? `${r.path} @ ${r.bps || "?"}` : "no device") + (d.stale ? " (stale)" : "");
    $("g-fix").textContent = d.fix === "3D" ? "3D fix" : d.fix === "2D" ? "2D fix" : "no fix";
    $("g-used").textContent = `${d.sats_used} of ${d.sats_seen}`; $("g-counts").textContent = `${d.sats_seen} in view · ${d.sats_used} used`; $("g-tracked").textContent = `${d.sats_seen} tracked`;
    const p = d.pps || {}; $("g-pps").innerHTML = p.pulsing ? '<i class="dot ok"></i>Pulsing' : p.present ? '<i class="dot warn"></i>Present, no pulse yet' : '<i class="dot err"></i>Absent';
    $("g-hdop").textContent = fmt(d.hdop, 1); $("g-quality").textContent = d.fix_quality || "—";
    $("g-pos").textContent = (d.lat !== null && d.lat !== undefined) ? `${d.lat.toFixed(5)}, ${d.lon.toFixed(5)}` + (d.eph_m ? ` ±${d.eph_m.toFixed(0)} m` : "") : "—";
    $("g-motion").textContent = `${fmt(d.alt_m, 0, " m")} · ${fmt(d.speed_mps === null ? null : d.speed_mps * 1.94384, 1, " kn")} · ${fmt(d.track_deg, 0, "°")}`;
    $("g-time").textContent = d.gps_time || "—";
    const t = d.time || {}; $("g-tsrc").textContent = t.source ? `${t.source}` + (t.tracking && t.tracking.offset_s !== undefined ? ` (offset ${(t.tracking.offset_s * 1e6).toFixed(0)} µs)` : "") : "—";
    $("r-rtc").innerHTML = d.rtc_present ? '<i class="dot ok"></i>Present' : '<i class="dot err"></i>Absent';
    drawSky(d.satellites || []); drawBars(d.satellites || [], d.by_constellation || {});
    if (!desiredApplied && d.desired) { desiredApplied = true;
      (d.desired.constellations || []).forEach(n => { const e = $("con-" + n); if (e) e.checked = true; });
      $("g-sbas-on").checked = !!d.desired.sbas; $("g-sbas-svc").value = d.desired.sbas_service || "auto"; $("g-rate").value = String(d.desired.nav_rate_hz || 1); }
  }
  function updateReceiver(r) {
    if (r.error) { $("r-module").textContent = "read-back unavailable: " + r.error; return; }
    $("r-module").textContent = (r.version && r.version.module) || "—"; $("r-fw").textContent = (r.version && r.version.firmware) || "—";
    Object.entries(r.gnss || {}).forEach(([n, v]) => { const e = $("ch-" + n); if (e) e.textContent = `${v.channels} ch${v.enabled ? "" : " · off"}`; });
    const s = r.sbas || {};
    const prn = s.search_all ? "search all" : (s.prns && s.prns.length ? "PRN " + s.prns.join(", ") : "—");
    $("r-sbas").textContent = s.enabled === null || s.enabled === undefined ? "—" : (s.enabled ? `Enabled (${prn})` : "Disabled");
    $("g-sbas-state").textContent = "Receiver read-back: " + (s.enabled ? `enabled, ${prn}` : "disabled") + (s.usage && s.usage.diffcorr ? " · differential corrections on" : "");
  }
  async function poll() { try { updateStatus(await (await fetch("/api/gps", {cache: "no-store"})).json()); } catch (e) {} }
  async function pollReceiver() { try { updateReceiver(await (await fetch("/api/gps/receiver", {cache: "no-store"})).json()); } catch (e) {} }
  poll(); pollReceiver(); setInterval(() => { if (!document.hidden) poll(); }, 2000); setInterval(() => { if (!document.hidden) pollReceiver(); }, 30000);
})();
