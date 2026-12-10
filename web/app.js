// Plumbline frontend: recent sets column, upload -> progress (in place) -> results sheet.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtSize = (b) => (b > 1 << 20 ? (b / (1 << 20)).toFixed(1) + " MB" : Math.round(b / 1024) + " KB");
let file = null, pollTimer = null, clockTimer = null, recent = [], filter = "all", currentRate = 0.5;

// ---------- recent sets ----------
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const fmtDate = (ts) => { const d = new Date(ts * 1000); return `${d.getDate()} ${MONTHS[d.getMonth()]}`; };
const short = (ex) => (/(\(([^)]+)\))/.exec(ex)?.[2] || ex);

async function loadRecent() {
  try { recent = (await fetch("/api/jobs").then((r) => r.json())).jobs || []; } catch { recent = []; }
  $("count").textContent = String(recent.length).padStart(2, "0");
  renderList();
}
function renderList() {
  const items = recent.filter((j) => filter === "all" || j.state === filter || (j.faults || []).includes(filter));
  if (!items.length) {
    $("list").innerHTML = `<div class="empty">${recent.length ? "No sets match this filter" : "No sets yet\nYour analyzed sets appear here"}</div>`;
    return;
  }
  $("list").innerHTML = items.map((j) => `
    <button class="card" data-id="${esc(j.id)}">
      <div class="thumb"><span class="state ${esc(j.state)}"></span>
        <video src="${esc(j.video_url)}#t=1" muted loop playsinline preload="metadata"></video></div>
      <div class="meta"><span>${esc(short(j.exercise))} / ${j.total} ${esc(j.unit)}${j.total === 1 ? "" : "s"}\n${esc(j.verdict)}</span>
        <span>${esc(fmtDate(j.created))}\n${j.state === "bad" ? "fix" : j.state === "good" ? "pass" : "retake"}</span></div>
    </button>`).join("");
  // play thumbnails only while hovered or visible, to keep the page light
  $("list").querySelectorAll(".card").forEach((c) => {
    const v = c.querySelector("video");
    c.addEventListener("mouseenter", () => v.play().catch(() => {}));
    c.addEventListener("mouseleave", () => v.pause());
    c.addEventListener("click", () => openJob(c.dataset.id));
  });
}
document.querySelectorAll(".chip[data-filter]").forEach((b) => b.addEventListener("click", () => {
  filter = b.dataset.filter;
  document.querySelectorAll(".chip[data-filter]").forEach((x) => x.classList.toggle("on", x === b));
  renderList();
}));

// ---------- setup ----------
async function loadExercises() {
  const sel = $("lift");
  try {
    const r = await fetch("/api/exercises").then((r) => r.json());
    sel.innerHTML = r.exercises.map((e) => `<option value="${esc(e.id)}">${esc(short(e.name))} · ${esc(e.view)} view</option>`).join("")
      + `<option disabled>Squat · soon</option><option disabled>Bench · soon</option>`;
    if (!r.llm_available) {
      $("use-llm").checked = false; $("use-llm").disabled = true;
      $("llm-note").textContent = "Off · add OPENROUTER_API_KEY to .env";
    }
  } catch { sel.innerHTML = `<option value="rdl">RDL · side view</option>`; }
}

function setFile(f) {
  file = f; $("form-error").hidden = true;
  document.querySelector(".drop-empty").hidden = !!f;
  document.querySelector(".drop-file").hidden = !f;
  $("submit").disabled = !f;
  if (f) {
    $("file-name").textContent = f.name; $("file-size").textContent = fmtSize(f.size);
    const v = $("preview"); v.src = URL.createObjectURL(f);
    v.onloadeddata = () => { v.currentTime = Math.min(1, v.duration / 2 || 0); };
  } else $("file").value = "";
}
const dz = $("dropzone");
$("file").addEventListener("change", (e) => setFile(e.target.files[0] || null));
dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("file").click(); } });
["dragenter", "dragover"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
["dragleave", "drop"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.remove("drag"); }));
dz.addEventListener("drop", (e) => { const f = e.dataTransfer.files[0]; if (f) setFile(f); });
$("file-clear").addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); setFile(null); });

// ---------- submit ----------
$("upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file); fd.append("lift", $("lift").value);
  fd.append("crop", document.querySelector('input[name="crop"]:checked').value);
  fd.append("use_llm", $("use-llm").checked ? "true" : "false");
  const label = $("submit").firstElementChild;
  $("submit").disabled = true; label.textContent = "Uploading";
  try {
    const res = await fetch("/api/analyze", { method: "POST", body: fd });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || "Upload failed");
    startProgress(body.job_id, file.name);
  } catch (err) {
    $("form-error").textContent = err.message; $("form-error").hidden = false;
  } finally { $("submit").disabled = !file; label.textContent = "Analyze my form"; }
});

// ---------- progress (replaces the form in the right column) ----------
function showProgress(on) { $("upload-form").hidden = on; $("progress").hidden = !on; }
function startProgress(jobId, name) {
  history.replaceState(null, "", "?job=" + jobId);
  showProgress(true);
  $("progress-file").textContent = name || "Your set";
  $("progress-error").hidden = true; $("progress-back").hidden = true;
  $("progress-title").textContent = "Runs on this computer";
  const t0 = Date.now();
  clearInterval(clockTimer);
  clockTimer = setInterval(() => { $("elapsed").textContent = Math.round((Date.now() - t0) / 1000) + "s"; }, 500);
  poll(jobId);
}
async function poll(jobId) {
  clearTimeout(pollTimer);
  let job;
  try {
    const res = await fetch("/api/jobs/" + jobId);
    if (!res.ok) throw new Error("This analysis wasn't found");
    job = await res.json();
  } catch (err) { return failProgress(err.message); }
  document.querySelectorAll("#steps li").forEach((li) => {
    const n = +li.dataset.step;
    li.className = n < job.step ? "done" : n === job.step ? "active" : "";
  });
  if (job.status === "queued" && job.queue_position) $("progress-title").textContent = "Waiting for another set to finish";
  if (job.status === "done") {
    clearInterval(clockTimer); showProgress(false); setFile(null); loadRecent();
    return renderResults(jobId, job.report);
  }
  if (job.status === "error") return failProgress("Something went wrong: " + job.error);
  pollTimer = setTimeout(() => poll(jobId), 700);
}
function failProgress(msg) {
  clearInterval(clockTimer); showProgress(true);
  $("progress-title").textContent = "Analysis failed";
  $("progress-error").textContent = msg; $("progress-error").hidden = false; $("progress-back").hidden = false;
}
$("progress-back").addEventListener("click", () => { history.replaceState(null, "", "/"); showProgress(false); });

async function openJob(id) {
  try {
    const job = await fetch("/api/jobs/" + id).then((r) => r.json());
    if (job.status === "done") { history.replaceState(null, "", "?job=" + id); renderResults(id, job.report); }
  } catch { /* ignore */ }
}

// ---------- results sheet ----------
const fmtRule = (c) => {
  const u = c.metric === "load_offset" ? "" : "°";
  if (c.min != null && c.max != null) return `${c.min}${u} to ${c.max}${u}`;
  if (c.min != null) return `≥ ${c.min}${u}`;
  if (c.max != null) return `≤ ${c.max}${u}`;
  return "";
};

function renderResults(jobId, rep) {
  $("sheet").hidden = false; $("sheet").scrollTop = 0;
  window.plumbBody?.pause(true);
  const s = rep.summary, unit = s.unit, cfg = rep.checks_config || {};
  $("res-exercise").textContent = `${rep.exercise} · ${s.total} ${unit}${s.total === 1 ? "" : "s"} measured`;
  let state;
  if (s.judged === 0) {
    state = "unknown"; $("res-verdict").textContent = "Couldn't judge this set";
    $("fix-cue").textContent = "Film from the side with your whole body visible and nothing covering your legs.";
  } else if (s.faults.length) {
    state = "bad"; $("res-verdict").textContent = cfg[s.faults[0].check]?.short || s.faults[0].label;
    $("fix-cue").textContent = s.faults[0].cue;
  } else {
    state = "good"; $("res-verdict").textContent = "Solid set";
    $("fix-cue").textContent = "Every measured check passed. Keep it consistent and add weight gradually.";
  }
  $("res-verdict").className = state;
  $("fix-card").className = "fix " + (state === "bad" ? "" : state);
  $("fix-card").querySelector(".fix-label").textContent = state === "bad" ? "[your one fix]" : state === "good" ? "[next set]" : "[film it again]";

  const v = $("result-video");
  v.src = `/api/jobs/${jobId}/video`;
  v.addEventListener("loadedmetadata", () => { v.playbackRate = currentRate; }, { once: true });
  $("dl-video").href = `/api/jobs/${jobId}/video`;
  $("dl-report").href = `/api/jobs/${jobId}/report`;

  $("feedback").textContent = rep.feedback;
  $("fb-source").textContent = rep.feedback_source === "llm" ? "· ai-worded" : "· template";

  const results = rep.results || [];
  $("checks").innerHTML = Object.entries(cfg).map(([cid, c]) => {
    const judged = results.map((r) => r.checks[cid] || {}).map((x, k) => ({ id: results[k].id, ...x }))
      .filter((p) => p.passed !== null && p.passed !== undefined);
    const fails = judged.filter((p) => p.passed === false);
    let dot = "", status, cls = "";
    if (!judged.length) status = "Not measured";
    else if (fails.length) { dot = cls = "fail"; status = `Fix · ${unit} ${fails.map((f) => f.id).join(", ")}`; }
    else { dot = "pass"; status = `Pass · ${judged.length}/${judged.length}`; }
    const phase = c.phase === "top" ? "at the top" : "at the bottom";
    return `<li><span class="dot ${dot}"></span>
      <span class="check-name">${esc(c.label)}<span class="check-rule"><span class="mono">${esc(fmtRule(c))}</span> ${phase}</span></span>
      <span class="check-status ${cls}">${esc(status)}</span></li>`;
  }).join("");

  renderTable(rep, cfg);
  const notes = [...(rep.notes || [])];
  if (rep.person_found_pct != null && rep.person_found_pct < 90) notes.push(`A person was only found in ${rep.person_found_pct}% of frames`);
  $("notes").innerHTML = notes.map((n) => `<li>${esc(n)}</li>`).join("");
}

function renderTable(rep, cfg) {
  const results = Object.fromEntries((rep.results || []).map((r) => [r.id, r.checks]));
  const statusCell = (id) => {
    const checks = results[id] || {};
    const bad = Object.entries(checks).filter(([, c]) => c.passed === false).map(([cid]) => cfg[cid]?.short || cfg[cid]?.label || cid);
    const any = Object.values(checks).some((c) => c.passed !== null && c.passed !== undefined);
    if (!any) return `<span class="chip na">Not judged</span>`;
    return bad.length ? `<span class="chip bad">${esc(bad.join(" · "))}</span>` : `<span class="chip ok">Good</span>`;
  };
  const failCls = (id, cid) => (results[id]?.[cid]?.passed === false ? ' class="fail"' : "");
  const n = (v, d = 0) => (v == null || Number.isNaN(v) ? "–" : (+v).toFixed(d));
  const ARC = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 10H11M2 10L8 2"/><path d="M7 10A5 5 0 0 0 5 6"/></svg>';
  const a = (v) => (v == null || Number.isNaN(v) ? "–" : `<span class="ang">${ARC}${Math.round(v)}°</span>`);
  if (rep.mode === "reps") {
    $("table-title").textContent = "[rep by rep]";
    $("table-note").textContent = "· angles at the bottom, lockout at the top";
    $("reps").innerHTML = `<thead><tr><th>Rep</th><th>Down</th><th>Up</th><th>Hinge</th><th>Knee</th><th>Shin</th><th>Lockout</th><th>Result</th></tr></thead><tbody>` +
      rep.detail.map((r) => `<tr><td>${String(r.index).padStart(2, "0")}</td><td>${n(r.lowering_s, 1)}s</td><td>${n(r.rising_s, 1)}s</td>
        <td>${a(r.depth_torso_deg)}</td><td${failCls(r.index, "knee_soft_not_squat")}>${a(r.bottom_knee_deg)}</td>
        <td${failCls(r.index, "shin_vertical")}>${a(r.bottom_shin_deg)}</td><td${failCls(r.index, "lockout")}>${a(r.top_hip_deg)}</td>
        <td>${statusCell(r.index)}</td></tr>`).join("") + "</tbody>";
  } else {
    $("table-title").textContent = "[what it measured]";
    $("table-note").textContent = "· no clear reps, each part judged at its deepest point";
    $("reps").innerHTML = `<thead><tr><th>Part</th><th>Time</th><th>Hinge</th><th>Knee</th><th>Shin</th><th>Result</th></tr></thead><tbody>` +
      rep.detail.map((r) => `<tr><td>${String(r.segment + 1).padStart(2, "0")}</td><td>${n(r.t_start, 1)}–${n(r.t_end, 1)}s</td>
        <td>${r.visible ? a(r.torso) : "–"}</td><td${failCls(r.segment + 1, "knee_soft_not_squat")}>${r.visible ? a(r.knee) : "–"}</td>
        <td${failCls(r.segment + 1, "shin_vertical")}>${r.visible ? a(r.shin) : "–"}</td><td>${statusCell(r.segment + 1)}</td></tr>`).join("") + "</tbody>";
  }
}

document.querySelectorAll(".speed button").forEach((b) => b.addEventListener("click", () => {
  currentRate = +b.dataset.rate; $("result-video").playbackRate = currentRate;
  document.querySelectorAll(".speed button").forEach((x) => x.classList.toggle("on", x === b));
}));
function closeSheet() {
  $("sheet").hidden = true; $("result-video").pause(); $("result-video").removeAttribute("src");
  history.replaceState(null, "", "/"); window.plumbBody?.pause(false);
}
$("again").addEventListener("click", closeSheet);
addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("sheet").hidden) closeSheet(); });

// ---------- boot ----------
loadExercises();
loadRecent();
const jobParam = new URLSearchParams(location.search).get("job");
if (jobParam && /^[0-9a-f]{32}$/.test(jobParam)) startProgress(jobParam, "");
