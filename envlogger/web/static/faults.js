// Faults page: refresh the active list every 3 s without reloading; render "since" as age.
(function () {
  const HINTS = {"1":"USB stick: inserted? labelled ENVLOG, exFAT? not full?","2":"Sensor wiring: IMU Grove lead (white=SDA, yellow=SCL); i2cdetect -y 1","3":"Set the clock from the browser (Time page) or give the GPS sky view","4":"GPS HAT seated? antenna connected? journalctl -u gpsd -b","5":"Power supply / lead; journalctl -u envlogger -b"};
  const age = ts => { const s = Math.max(0, Math.round(Date.now()/1000 - ts)); return s < 90 ? s + " s" : s < 5400 ? Math.round(s/60) + " min" : (s/3600).toFixed(1) + " h"; };
  const esc = t => String(t ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  async function poll() {
    try {
      const a = await (await fetch("/api/faults", {cache: "no-store"})).json(); if (a.error) return;
      document.getElementById("f-count").textContent = `(${a.length})`;
      const rows = a.map(f => `<tr class="f-${f.class}"><td><b>${f.code}</b></td><td>${f.class}</td><td>${esc(f.text)}</td><td>${age(f.since)}</td><td class="muted">${esc(f.detail)}</td><td class="muted">${HINTS[f.code[1]] || ""}</td></tr>`).join("");
      document.getElementById("f-active").innerHTML = `<tr><th>Code</th><th>Class</th><th>Text</th><th>Since</th><th>Detail</th><th>What to check</th></tr>` + (rows || `<tr><td colspan="6" class="ok">No faults</td></tr>`);
    } catch (e) {}
  }
  document.querySelectorAll("td.since").forEach(td => td.textContent = age(parseFloat(td.dataset.ts)));
  poll(); setInterval(() => { if (!document.hidden) poll(); }, 3000);
})();
