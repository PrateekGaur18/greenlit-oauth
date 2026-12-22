const box = document.getElementById("run"), log = document.getElementById("log"), clock = document.getElementById("clock");
const live = box.dataset.status === "running", t0 = Date.now() - 1000 * box.dataset.age;
const names = {search: "Searched", read: "Read", found: "Found", claim: "Noted", note: "Checked"};
const labels = {official: "Official source", community: "Community report", unknown: "Not published"};
if (live) setInterval(() => { const s = Math.floor((Date.now() - t0) / 1000); clock.textContent = Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }, 500);
const src = new EventSource("/run/" + box.dataset.id + "/events");
src.onmessage = (e) => {
  const d = JSON.parse(e.data), li = document.createElement("li");
  li.className = d.kind;
  if (d.kind === "phase") { if (live) document.getElementById("phase").textContent = d.text; li.textContent = d.text; }
  else {
    const k = document.createElement("span"); k.textContent = names[d.kind] || ""; li.append(k, " " + d.text);
    if (d.label) { const s = document.createElement("small"); s.className = "tag " + d.label; s.textContent = labels[d.label]; li.append(" ", s); }
  }
  log.append(li);
};
src.addEventListener("end", (e) => {
  src.close();
  if (!live) return;
  const d = JSON.parse(e.data);
  location.replace(d.slug ? "/g/" + d.slug : location.href);
});
