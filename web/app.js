// Plumbline frontend: recent sets column, upload -> progress (in place) -> results sheet.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtSize = (b) => (b > 1 << 20 ? (b / (1 << 20)).toFixed(1) + " MB" : Math.round(b / 1024) + " KB");
let file = null, pollTimer = null, clockTimer = null, recent = [], filter = "all", currentRate = 0.5;
let lastResult = null, lastJobId = null, lastSettings = null, progKey = null, exercises = [];
let chat = { job: null, messages: [], available: false, busy: false };   // coach chat for the open set
const { t } = window.I18N;
const unitWord = (u, n) => window.I18N.unit(u, n);

// Check and exercise text comes from exercises/*.yaml in every language, looked up by ID at render
// time, so sets analyzed before a language switch are shown in the current language too.
// Keyed by lift: several lifts have a "lockout" check with different words. Sets saved before
// lifts were stored are RDL sets.
let CHECKS = {}, EXNAMES = {}, EXINFO = {}, curLift = "rdl";
const tr = (o, field, fallback = "") => o?.i18n?.[window.I18N.lang]?.[field] ?? o?.[field] ?? fallback;
const ct = (cid, field, fallback = "", lift = curLift) => tr(CHECKS[lift]?.[cid], field, fallback);
const exName = (en) => EXNAMES[en]?.[window.I18N.lang] || en;

// ---------- recent sets ----------
const fmtDate = (ts) => new Intl.DateTimeFormat(window.I18N.lang, { day: "numeric", month: "short" }).format(new Date(ts * 1000));
const short = (ex) => (/(\(([^)]+)\))/.exec(ex)?.[2] || ex);

async function loadRecent() {
  try { recent = (await fetch("/api/jobs").then((r) => r.json())).jobs || []; } catch { recent = []; }
  renderCount(); renderLiftChips();
  renderList();
}
function renderCount() {
  $("count").textContent = recent.length;
  $("count-unit").textContent = unitWord("set", recent.length);
  $("chips").hidden = recent.length < 2;             // nothing to filter on a first visit
}
function verdictOf(j) {
  if (j.state === "good") return t("list.solid");
  if (j.state !== "bad") return t("list.not_judged");
  const cid = (j.faults || [])[0];
  return cid ? ct(cid, "short", j.verdict, j.lift || "rdl") : j.verdict;
}
function renderList() {
  const items = recent.filter((j) => filter === "all" || j.state === filter || filter === "lift:" + (j.lift || "rdl"));
  if (!items.length) {
    $("list").innerHTML = `<div class="empty">${esc(recent.length ? t("list.none_match") : t("list.empty"))}</div>`;
    return;
  }
  $("list").innerHTML = items.map((j) => `
    <button class="card" data-id="${esc(j.id)}">
      <div class="thumb"><span class="state ${esc(j.state)}"></span>
        <video src="${esc(j.video_url)}#t=1" muted loop playsinline preload="metadata"></video></div>
      <div class="meta"><span>${esc(short(j.exercise))} / ${j.total} ${esc(unitWord(j.unit, j.total))}\n${esc(verdictOf(j))}</span>
        <span>${esc(fmtDate(j.created))}\n${t(j.state === "bad" ? "list.fix" : j.state === "good" ? "list.pass" : "list.retake")}</span></div>
    </button>`).join("");
  // play thumbnails only while hovered or visible, to keep the page light
  $("list").querySelectorAll(".card").forEach((c) => {
    const v = c.querySelector("video");
    c.addEventListener("mouseenter", () => v.play().catch(() => {}));
    c.addEventListener("mouseleave", () => v.pause());
    c.addEventListener("click", () => openJob(c.dataset.id));
  });
}
$("chips").addEventListener("click", (e) => {
  const b = e.target.closest(".chip[data-filter]");
  if (!b) return;
  filter = b.dataset.filter;
  document.querySelectorAll(".chip[data-filter]").forEach((x) => x.classList.toggle("on", x === b));
  renderList();
});
// One chip per lift, after the fixed All / Needs a fix / Solid.
function renderLiftChips() {
  document.querySelectorAll(".chip[data-lift]").forEach((x) => x.remove());
  const used = new Set(recent.map((j) => j.lift || "rdl"));   // only lifts that have sets
  $("chips").insertAdjacentHTML("beforeend", exercises.filter((e) => used.has(e.id)).map((e) =>
    `<button class="chip${filter === "lift:" + e.id ? " on" : ""}" data-filter="lift:${esc(e.id)}" data-lift="${esc(e.id)}">${esc(liftShort(e))}</button>`).join(""));
}
const liftShort = (e) => short(exName(e.name));

// ---------- setup ----------
async function loadExercises() {
  const sel = $("lift");
  try {
    const r = await fetch("/api/exercises").then((r) => r.json());
    exercises = r.exercises;
    for (const e of exercises) {
      CHECKS[e.id] = e.checks || {}; EXINFO[e.id] = e;
      EXNAMES[e.name] = Object.fromEntries(Object.entries(e.i18n || {}).map(([l, v]) => [l, v.name]));
    }
  } catch { exercises = []; }
  renderLifts(); renderLiftChips(); renderList();
  if (lastResult && !$("sheet").hidden) renderResultText(lastResult);   // a result opened from ?job= before this loaded
  try { applyLlm(await fetch("/api/settings").then((r) => r.json())); } catch { /* keep the default text */ }
}
function renderLifts() {
  const sel = $("lift"), keep = sel.value;
  const opts = exercises.length
    ? exercises.map((e) => `<option value="${esc(e.id)}">${esc(t("lift.view", { name: liftShort(e), view: t("view." + e.view) }))}</option>`).join("")
    : `<option value="rdl">${esc(t("lift.view", { name: "RDL", view: t("view.side") }))}</option>`;
  sel.innerHTML = opts;
  if (keep) sel.value = keep;
  renderFilm();
}
// Filming tips: the lift's own when its YAML has them, the general ones (in the page) otherwise.
function renderFilm() {
  const e = EXINFO[$("lift").value];
  const tips = e?.film_i18n?.[window.I18N.lang] || e?.film;
  document.querySelectorAll('[data-i18n^="film."]').forEach((li) => {
    const m = /^film\.(\d)$/.exec(li.dataset.i18n);
    if (m) li.textContent = tips?.[+m[1] - 1] ?? t(li.dataset.i18n);
  });
  document.querySelector(".film-fig").toggleAttribute("hidden", !!e && e.film_figure === false);   // an SVG has no .hidden
}
$("lift").addEventListener("change", renderFilm);

function setFile(f) {
  file = f; $("form-error").hidden = true;
  document.querySelector(".drop-empty").hidden = !!f;
  document.querySelector(".drop-file").hidden = !f;
  $("submit").disabled = !f;
  $("submit-hint").hidden = !!f;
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
  fd.append("lang", window.I18N.lang);
  const label = $("submit-label");
  $("submit").disabled = true; label.textContent = t("uploading");
  try {
    const res = await fetch("/api/analyze", { method: "POST", body: fd });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || t("upload_failed"));
    startProgress(body.job_id, file.name);
  } catch (err) {
    $("form-error").textContent = err.message; $("form-error").hidden = false;
  } finally { $("submit").disabled = !file; label.textContent = t("submit"); }
});

// ---------- progress (replaces the form in the right column) ----------
function setProgTitle(key) { progKey = key; $("progress-title").textContent = t(key); }
function showProgress(on) { $("upload-form").hidden = on; $("progress").hidden = !on; }
function startProgress(jobId, name) {
  history.replaceState(null, "", "?job=" + jobId);
  showProgress(true);
  $("progress-file").textContent = name || t("prog.your_set");
  $("progress-error").hidden = true; $("progress-back").hidden = true;
  setProgTitle("prog.local");
  const t0 = Date.now();
  clearInterval(clockTimer);
  clockTimer = setInterval(() => { $("elapsed").textContent = Math.round((Date.now() - t0) / 1000) + "s"; }, 500);
  poll(jobId);
}
async function poll(jobId) {
  clearTimeout(pollTimer);
  let job;
  try {
    const res = await fetch(`/api/jobs/${jobId}?lang=${window.I18N.lang}`);
    if (!res.ok) throw new Error(t("prog.not_found"));
    job = await res.json();
  } catch (err) { return failProgress(err.message); }
  document.querySelectorAll("#steps li").forEach((li) => {
    const n = +li.dataset.step;
    li.className = n < job.step ? "done" : n === job.step ? "active" : "";
  });
  if (job.status === "queued" && job.queue_position) setProgTitle("prog.waiting");
  if (job.status === "done") {
    clearInterval(clockTimer); showProgress(false); setFile(null); loadRecent();
    return renderResults(jobId, job.report);
  }
  if (job.status === "error") return failProgress(t("prog.went_wrong", { err: job.error }));
  pollTimer = setTimeout(() => poll(jobId), 700);
}
function failProgress(msg) {
  clearInterval(clockTimer); showProgress(true);
  setProgTitle("prog.failed");
  $("progress-error").textContent = msg; $("progress-error").hidden = false; $("progress-back").hidden = false;
}
$("progress-back").addEventListener("click", () => { history.replaceState(null, "", "/"); showProgress(false); });

async function openJob(id) {
  try {
    const job = await fetch(`/api/jobs/${id}?lang=${window.I18N.lang}`).then((r) => r.json());
    if (job.status === "done") { history.replaceState(null, "", "?job=" + id); renderResults(id, job.report); }
  } catch { /* ignore */ }
}

// ---------- results sheet ----------
const fmtRule = (c) => {
  const u = c.unit ?? (c.metric === "load_offset" ? "" : "°");
  if (c.min != null && c.max != null) return t("chk.range", { min: c.min + u, max: c.max + u });
  if (c.min != null) return `≥ ${c.min}${u}`;
  if (c.max != null) return `≤ ${c.max}${u}`;
  return "";
};

function renderResults(jobId, rep) {
  $("sheet").hidden = false; $("sheet").scrollTop = 0;
  window.plumbBody?.pause(true);
  const v = $("result-video");
  v.src = `/api/jobs/${jobId}/video`;
  v.addEventListener("loadedmetadata", () => { v.playbackRate = currentRate; }, { once: true });
  $("dl-video").href = `/api/jobs/${jobId}/video`;
  $("dl-report").href = `/api/jobs/${jobId}/report`;
  lastResult = rep; lastJobId = jobId;
  renderResultText(rep);
  loadChat(jobId);
}
// After a language switch, ask again: template notes come back rebuilt in the new language.
async function refreshNotes() {
  if (!lastJobId || $("sheet").hidden) return;
  try {
    const job = await fetch(`/api/jobs/${lastJobId}?lang=${window.I18N.lang}`).then((r) => r.json());
    if (job.status === "done" && !$("sheet").hidden) { lastResult = job.report; renderResultText(job.report); }
  } catch { /* keep what is shown */ }
}

const WHY = { no_key: "why.no_key", rejected: "why.rejected", no_credits: "why.no_credits", model_not_found: "why.model_not_found",
              rate_limited: "why.rate_limited", empty: "why.empty", unreachable: "why.unreachable" };
function whyText(note) {
  if (!note) return "";
  if (WHY[note]) return t(WHY[note]);
  const m = /^error_(\d+)$/.exec(note);
  return m ? t("why.error", { code: m[1] }) : note;      // older reports stored English sentences
}

function renderResultText(rep) {
  curLift = rep.lift || "rdl";
  const s = rep.summary, unit = s.unit, cfg = rep.checks_config || {};
  $("untuned").hidden = rep.tuned !== false;
  const sn = rep.style_note, snText = sn && tr(EXINFO[curLift]?.style_note, "text", "");
  $("style-note").hidden = !snText;
  if (snText) $("style-note").textContent = snText.replace("{value}", sn.value);
  // Lifts filmable from several angles (the bench): say which angle was found and what it can't see.
  $("view-note").hidden = !rep.view_detected;
  if (rep.view_detected) $("view-note").textContent = `${t("res.view", { view: t("view." + rep.view) })} ${t("res.view_" + rep.view)}`;
  $("res-exercise").textContent = t("res.measured", { exercise: exName(rep.exercise), n: s.total, unit: unitWord(unit, s.total) });
  let state;
  if (s.judged === 0) {
    state = "unknown"; $("res-verdict").textContent = t("res.unjudged");
    $("fix-cue").textContent = t("res.unjudged_cue");
  } else if (s.faults.length) {
    const cid = s.faults[0].check;
    state = "bad"; $("res-verdict").textContent = ct(cid, "short", cfg[cid]?.short || s.faults[0].label);
    $("fix-cue").textContent = ct(cid, "cue", s.faults[0].cue);
  } else {
    state = "good"; $("res-verdict").textContent = t("res.solid");
    $("fix-cue").textContent = t("res.solid_cue");
  }
  $("res-verdict").className = state;
  $("fix-card").className = "fix " + (state === "bad" ? "" : state);
  $("fix-card").querySelector(".fix-label").textContent = t(state === "bad" ? "res.fix_h" : state === "good" ? "res.next_h" : "res.again_h");

  // The coach notes were written once, in the language chosen at analysis time.
  $("feedback").textContent = rep.feedback;
  $("feedback").lang = rep.lang || "en";
  $("fb-lang").hidden = (rep.lang || "en") === window.I18N.lang;
  $("fb-source").textContent = rep.feedback_source === "llm" ? t("res.ai")
    : rep.feedback_note ? t("res.template_why", { why: whyText(rep.feedback_note) }) : t("res.template");

  const results = rep.results || [];
  $("checks").innerHTML = Object.entries(cfg).map(([cid, c]) => {
    const judged = results.map((r) => r.checks[cid] || {}).map((x, k) => ({ id: results[k].id, ...x }))
      .filter((p) => p.passed !== null && p.passed !== undefined);
    const fails = judged.filter((p) => p.passed === false);
    let dot = "", status, cls = "";
    if (!judged.length) status = t("chk.not_measured");
    else if (fails.length) { dot = cls = "fail"; status = t("chk.fix", { unit: window.I18N.unitList(unit, fails.length), ids: fails.map((f) => f.id).join(", ") }); }
    else { dot = "pass"; status = t("chk.pass", { n: judged.length }); }
    const phase = t(c.phase === "top" ? "chk.top" : "chk.bottom");
    return `<li><span class="dot ${dot}"></span>
      <span class="check-name">${esc(ct(cid, "label", c.label))}<span class="check-rule"><span class="mono">${esc(fmtRule(c))}</span> ${esc(phase)}</span></span>
      <span class="check-status ${cls}">${esc(status)}</span></li>`;
  }).join("");

  renderTable(rep, cfg);
  renderWorst(rep, cfg);
  renderDrift(rep);
  const notes = (rep.notes || []).map((n) => {
    const m = /^Detected (\d+) hard cuts/.exec(n);
    return m ? t("res.hard_cuts", { n: m[1] }) : n;
  });
  if (rep.person_found_pct != null && rep.person_found_pct < 90) notes.push(t("res.person_pct", { pct: rep.person_found_pct }));
  $("notes").innerHTML = notes.map((n) => `<li>${esc(n)}</li>`).join("");
}

// Sets analyzed since lifts became configurable carry their own columns; older RDL sets use the fixed layout below.
function renderTableCols(rep, cfg) {
  const results = Object.fromEntries((rep.results || []).map((r) => [r.id, r.checks]));
  const cols = rep.columns, info = EXINFO[curLift]?.columns || [];
  const label = (c) => tr(info.find((x) => x.id === c.id), "label", c.id);
  const val = (r, c) => {
    const v = r[`${c.metric}@${c.at}`];
    if (v == null || Number.isNaN(v)) return "–";
    const u = c.unit ?? "°";
    if (u === "%") return `${v < 0 ? "−" : v > 0 && c.metric === "hip_depth" ? "+" : ""}${Math.abs(Math.round(v * 100))}%`;
    return u === "°" ? `<span class="ang">${ARC}${Math.round(v)}°</span>` : (+v).toFixed(2);
  };
  const cell = (id, r, c) => `<td${c.check && results[id]?.[c.check]?.passed === false ? ' class="fail"' : ""}>${val(r, c)}</td>`;
  const head = (keys) => keys.map((k) => `<th>${esc(t("tbl." + k))}</th>`).join("");
  const note = (c) => tr(info.find((x) => x.id === c.id), "note", "");
  const th = (c) => (note(c) ? `<th title="${esc(note(c))}" class="has-note">${esc(label(c))}</th>` : `<th>${esc(label(c))}</th>`);
  const colHead = cols.map(th).join("");
  if (rep.mode === "reps") {
    $("table-title").textContent = t("tbl.reps_h");
    $("table-note").textContent = t("tbl.cols_note");
    $("reps").innerHTML = `<thead><tr>${head(["rep", "down", "up"])}${colHead}${head(["result"])}</tr></thead><tbody>` +
      rep.detail.map((r) => `<tr class="seek" data-t="${r.start_s}" tabindex="0" title="${esc(t("row.play"))}">
        <td>${String(r.index).padStart(2, "0")}</td><td>${(+r.lowering_s).toFixed(1)}s</td><td>${(+r.rising_s).toFixed(1)}s</td>
        ${cols.map((c) => cell(r.index, r, c)).join("")}<td>${statusCellFor(results, cfg, r.index)}</td></tr>`).join("") + "</tbody>";
  } else {
    $("table-title").textContent = t("tbl.parts_h");
    $("table-note").textContent = t("tbl.parts_note");
    const bottomCols = cols.filter((c) => c.at !== "top");
    $("reps").innerHTML = `<thead><tr>${head(["part", "time"])}${bottomCols.map(th).join("")}${head(["result"])}</tr></thead><tbody>` +
      rep.detail.map((r) => `<tr><td>${String(r.segment + 1).padStart(2, "0")}</td><td>${(+r.t_start).toFixed(1)}–${(+r.t_end).toFixed(1)}s</td>
        ${bottomCols.map((c) => (r.visible ? cell(r.segment + 1, r, c) : "<td>–</td>")).join("")}<td>${statusCellFor(results, cfg, r.segment + 1)}</td></tr>`).join("") + "</tbody>";
  }
}
const ARC = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 10H11M2 10L8 2"/><path d="M7 10A5 5 0 0 0 5 6"/></svg>';
function statusCellFor(results, cfg, id) {
  const checks = results[id] || {};
  const bad = Object.entries(checks).filter(([, c]) => c.passed === false).map(([cid]) => ct(cid, "short", cfg[cid]?.short || cfg[cid]?.label || cid));
  const any = Object.values(checks).some((c) => c.passed !== null && c.passed !== undefined);
  if (!any) return `<span class="chip na">${esc(t("tbl.not_judged"))}</span>`;
  return bad.length ? `<span class="chip bad">${esc(bad.join(" · "))}</span>` : `<span class="chip ok">${esc(t("tbl.good"))}</span>`;
}

function renderTable(rep, cfg) {
  if (rep.columns) return renderTableCols(rep, cfg);
  const results = Object.fromEntries((rep.results || []).map((r) => [r.id, r.checks]));
  const statusCell = (id) => {
    const checks = results[id] || {};
    const bad = Object.entries(checks).filter(([, c]) => c.passed === false).map(([cid]) => ct(cid, "short", cfg[cid]?.short || cfg[cid]?.label || cid));
    const any = Object.values(checks).some((c) => c.passed !== null && c.passed !== undefined);
    if (!any) return `<span class="chip na">${esc(t("tbl.not_judged"))}</span>`;
    return bad.length ? `<span class="chip bad">${esc(bad.join(" · "))}</span>` : `<span class="chip ok">${esc(t("tbl.good"))}</span>`;
  };
  const failCls = (id, cid) => (results[id]?.[cid]?.passed === false ? ' class="fail"' : "");
  const n = (v, d = 0) => (v == null || Number.isNaN(v) ? "–" : (+v).toFixed(d));
  const th = (...keys) => keys.map((k) => `<th>${esc(t("tbl." + k))}</th>`).join("");
  const a = (v) => (v == null || Number.isNaN(v) ? "–" : `<span class="ang">${ARC}${Math.round(v)}°</span>`);
  if (rep.mode === "reps") {
    $("table-title").textContent = t("tbl.reps_h");
    $("table-note").textContent = t("tbl.reps_note");
    $("reps").innerHTML = `<thead><tr>${th("rep", "down", "up", "hinge", "knee", "shin", "lockout", "result")}</tr></thead><tbody>` +
      rep.detail.map((r) => `<tr${r.start_s != null ? ` class="seek" data-t="${r.start_s}" tabindex="0" title="${esc(t("row.play"))}"` : ""}><td>${String(r.index).padStart(2, "0")}</td><td>${n(r.lowering_s, 1)}s</td><td>${n(r.rising_s, 1)}s</td>
        <td>${a(r.depth_torso_deg)}</td><td${failCls(r.index, "knee_soft_not_squat")}>${a(r.bottom_knee_deg)}</td>
        <td${failCls(r.index, "shin_vertical")}>${a(r.bottom_shin_deg)}</td><td${failCls(r.index, "lockout")}>${a(r.top_hip_deg)}</td>
        <td>${statusCell(r.index)}</td></tr>`).join("") + "</tbody>";
  } else {
    $("table-title").textContent = t("tbl.parts_h");
    $("table-note").textContent = t("tbl.parts_note");
    $("reps").innerHTML = `<thead><tr>${th("part", "time", "hinge", "knee", "shin", "result")}</tr></thead><tbody>` +
      rep.detail.map((r) => `<tr><td>${String(r.segment + 1).padStart(2, "0")}</td><td>${n(r.t_start, 1)}–${n(r.t_end, 1)}s</td>
        <td>${r.visible ? a(r.torso) : "–"}</td><td${failCls(r.segment + 1, "knee_soft_not_squat")}>${r.visible ? a(r.knee) : "–"}</td>
        <td${failCls(r.segment + 1, "shin_vertical")}>${r.visible ? a(r.shin) : "–"}</td><td>${statusCell(r.segment + 1)}</td></tr>`).join("") + "</tbody>";
  }
}

// ---------- jump to a moment in the result video ----------
function seekTo(sec, pause = false) {
  const v = $("result-video");
  if (sec == null || !v.src) return;
  const go = () => { v.currentTime = Math.max(0, sec); if (pause) v.pause(); else v.play().catch(() => {}); };
  if (v.readyState >= 1) go(); else v.addEventListener("loadedmetadata", go, { once: true });
  v.scrollIntoView({ behavior: "smooth", block: "center" });
}
$("reps").addEventListener("click", (e) => { const tr = e.target.closest("tr.seek"); if (tr) seekTo(+tr.dataset.t); });
$("reps").addEventListener("keydown", (e) => {
  const tr = e.target.closest("tr.seek");
  if (tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); seekTo(+tr.dataset.t); }
});

// ---------- worst rep: the still at its bottom, with its failed checks ----------
function renderWorst(rep, cfg) {
  const w = rep.worst;
  $("worst").hidden = !w || !lastJobId;
  if (!w || !lastJobId) return;
  const img = $("worst-img");
  const src = `/api/jobs/${lastJobId}/worst.jpg`;
  if (img.getAttribute("src") !== src) img.src = src;
  img.onerror = () => { $("worst").hidden = true; };
  const fails = w.checks.map((cid) => ct(cid, "short", cfg[cid]?.short || cid)).join(" · ");
  img.alt = $("worst-cap").textContent = t("worst.cap", { n: w.rep, fails });
  $("worst-btn").onclick = () => seekTo(w.time_s, true);
}

// ---------- drift: each rep against your best of the first three ----------
// Two small charts (no shared axis: degrees and seconds don't mix), one neutral series each,
// the reference rep as a dashed line, drifted reps in red with a ring, and a tooltip per rep.
function renderDrift(rep) {
  const d = rep.drift || [], detail = rep.detail || [];
  const byRep = Object.fromEntries(detail.map((r) => [r.index, r]));
  // Older RDL sets stored depth_torso_deg / lowering_change_pct; newer ones store depth / tempo_change_pct.
  const old = !rep.columns;
  const depthOf = (r) => (old ? r.depth_torso_deg : r.depth);
  const lossOf = (x) => (old ? x.depth_loss_deg : x.depth_loss);
  const tempoPct = (x) => (old ? x.lowering_change_pct : x.tempo_change_pct);
  const phase = rep.tempo_phase || "lowering", tkey = phase + "_s";
  const refN = rep.reference_rep ?? d.find((x) => lossOf(x) === 0)?.rep;
  const ref = byRep[refN];
  const ok = rep.mode === "reps" && d.length >= 3 && !!ref;
  $("drift").hidden = !ok;
  if (!ok) return;
  const dc = old ? { label: t("drift.depth"), note: t("drift.depth_u").replace(/^·\s*/, ""), unit: "°" } : EXINFO[curLift]?.drift || {};
  const hasDepth = d.some((x) => lossOf(x) != null) && Number.isFinite(depthOf(ref));
  $("drift-note").textContent = t(hasDepth ? "drift.note" : "drift.note_fast", { n: refN });
  $("drift-depth-fig").hidden = !hasDepth;
  const pts = d.map((x) => ({ n: x.rep, r: byRep[x.rep], x })).filter((p) => p.r);
  if (hasDepth) {
    const label = tr(dc, "label", t("drift.depth")), u = dc.unit ?? "°", dp = u === "°" ? 0 : 2;
    $("drift-depth-l").textContent = label;
    $("drift-depth-u").textContent = "· " + tr(dc, "note", "");
    const better = rep.drift_better === "lower" ? -1 : 1;
    driftChart($("drift-depth"), pts.map((p) => ({ n: p.n, v: depthOf(p.r), flag: p.x.flag_depth,
      tip: t("drift.tip_depth", { n: p.n, v: (+depthOf(p.r)).toFixed(dp), d: fmtSigned(-lossOf(p.x) * (old ? 1 : better), dp), u }) })),
      depthOf(ref), u, dp, label, t("drift.ref", { n: refN }));
  }
  $("drift-tempo-l").textContent = t("drift.tempo_" + phase);
  $("drift-tempo-u").textContent = t("drift.tempo_" + phase + "_u");
  driftChart($("drift-tempo"), pts.map((p) => ({ n: p.n, v: p.r[tkey], flag: p.x.flag_tempo,
    tip: t("drift.tip_tempo", { n: p.n, v: (+p.r[tkey]).toFixed(1), d: fmtSigned(tempoPct(p.x), 0) }) })),
    ref[tkey], "s", 1, t("drift.tempo_" + phase), t("drift.ref", { n: refN }));
}
const fmtSigned = (v, dp) => (v > 0 ? "+" : v < 0 ? "−" : "±") + Math.abs(v).toFixed(dp);

function driftChart(el, data, refV, unit, dp, aria, refLabel) {
  const W = 360, H = 170, m = { l: 40, r: 12, t: 16, b: 26 };
  const vals = data.map((p) => p.v).concat(refV);
  const span = Math.max(...vals) - Math.min(...vals);
  const pad = Math.max(span * 0.15, unit === "s" ? 0.2 : 3);
  const lo = Math.min(...vals) - pad, hi = Math.max(...vals) + pad;
  const x = (i) => m.l + 8 + (data.length === 1 ? 0 : (i * (W - m.l - m.r - 16)) / (data.length - 1));
  const y = (v) => m.t + (1 - (v - lo) / (hi - lo)) * (H - m.t - m.b);
  const ticks = [lo + pad, (lo + hi) / 2, hi - pad];
  const fmt = (v) => v.toFixed(dp) + unit;
  const line = data.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(aria)}">
    ${ticks.map((v) => `<line class="grid" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/>
      <text class="axis" x="${m.l - 6}" y="${y(v)}" text-anchor="end" dominant-baseline="middle">${esc(fmt(v))}</text>`).join("")}
    <line class="ref" x1="${m.l}" x2="${W - m.r}" y1="${y(refV)}" y2="${y(refV)}"/>
    <text class="ref-label" x="${W - m.r}" y="${y(refV) - 5}" text-anchor="end">${esc(refLabel)}</text>
    <path class="series" d="${line}"/>
    ${data.map((p, i) => `<g class="pt${p.flag ? " flag" : ""}" data-tip="${esc(p.tip + (p.flag ? " · " + t("drift.flagged") : ""))}" tabindex="0">
      <circle class="hit" cx="${x(i)}" cy="${y(p.v)}" r="14"/>
      ${p.flag ? `<circle class="ring" cx="${x(i)}" cy="${y(p.v)}" r="7.5"/>` : ""}
      <circle class="dot" cx="${x(i)}" cy="${y(p.v)}" r="4"/>
      <text class="axis" x="${x(i)}" y="${H - 8}" text-anchor="middle">${p.n}</text></g>`).join("")}
  </svg>`;
}

// One tooltip for both charts: hover or focus a rep.
(() => {
  const tip = $("drift-tip"), box = $("drift");
  const show = (g) => {
    const dot = g.querySelector(".dot").getBoundingClientRect(), b = box.getBoundingClientRect();
    tip.textContent = g.dataset.tip; tip.hidden = false;
    const left = Math.min(Math.max(dot.left - b.left + dot.width / 2 - tip.offsetWidth / 2, 0), b.width - tip.offsetWidth);
    tip.style.left = left + "px"; tip.style.top = (dot.top - b.top - tip.offsetHeight - 10) + "px";
  };
  box.addEventListener("pointerover", (e) => { const g = e.target.closest(".pt"); if (g) show(g); });
  box.addEventListener("focusin", (e) => { const g = e.target.closest(".pt"); if (g) show(g); });
  box.addEventListener("pointerleave", () => { tip.hidden = true; });
  box.addEventListener("focusout", () => { tip.hidden = true; });
})();

document.querySelectorAll(".speed button").forEach((b) => b.addEventListener("click", () => {
  currentRate = +b.dataset.rate; $("result-video").playbackRate = currentRate;
  document.querySelectorAll(".speed button").forEach((x) => x.classList.toggle("on", x === b));
}));
function closeSheet() {
  $("sheet").hidden = true; $("result-video").pause(); $("result-video").removeAttribute("src"); lastResult = null;
  history.replaceState(null, "", "/"); window.plumbBody?.pause(false);
}
$("again").addEventListener("click", closeSheet);
addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("sheet").hidden) closeSheet(); });

// ---------- settings: own OpenRouter key and models ----------
let draftModels = [], draftModel = "", defaultModel = "";

// The Words row: on with the chosen model, or off until a key is saved.
function applyLlm(st) {
  lastSettings = st;
  if (chat.job) { chat.available = !!st.has_key; chat.model = st.model; renderChat(); }   // a key added in Settings turns the chat on
  const cb = $("use-llm"), wasOff = cb.disabled;
  cb.disabled = !st.has_key;
  if (!st.has_key) cb.checked = false;
  else if (wasOff) cb.checked = true;
  $("llm-note").innerHTML = st.has_key ? `${esc(t("words.on"))} <span class="lc">${esc(st.model)}</span>` : esc(t("words.off"));
  $("llm-settings").textContent = t(st.has_key ? "words.change" : "words.add_key");
}

function renderKey(st) {
  const s = $("key-status");
  s.classList.toggle("on", st.has_key);
  s.textContent = !st.has_key ? t("set.no_key")
    : t(st.key_source === "env" ? "set.key_env" : "set.key_saved", { hint: st.key_hint });
  $("key-clear").hidden = st.key_source !== "settings";
  $("key-input").placeholder = st.has_key ? t("set.key_replace") : "sk-or-…";
}

function renderModels() {
  $("model-list").innerHTML = draftModels.map((m, i) => `
    <label class="model-row">
      <input type="radio" name="model" value="${esc(m)}" ${m === draftModel ? "checked" : ""}>
      <span class="box" aria-hidden="true"></span>
      <span class="name">${esc(m)}${m === defaultModel ? `<span class="tag">${esc(t("set.default"))}</span>` : ""}</span>
      ${draftModels.length > 1 ? `<button type="button" class="link" data-remove="${i}" aria-label="${esc(t("set.remove_aria", { m }))}">${esc(t("set.remove"))}</button>` : "<span></span>"}
    </label>`).join("");
}
$("model-list").addEventListener("change", (e) => { if (e.target.name === "model") { draftModel = e.target.value; dirty(); } });
$("model-list").addEventListener("click", (e) => {
  const b = e.target.closest("[data-remove]"); if (!b) return;
  e.preventDefault();
  const [gone] = draftModels.splice(+b.dataset.remove, 1);
  if (gone === draftModel) draftModel = draftModels[0];
  renderModels(); dirty();
});

const MODEL_RE = /^[A-Za-z0-9._:\/@+\-]{1,120}$/;
function addModel() {
  const m = $("model-input").value.trim();
  if (!m) return;
  if (!MODEL_RE.test(m)) return settingsError(t("set.bad_model"));
  if (!draftModels.includes(m)) draftModels.push(m);
  draftModel = m; $("model-input").value = "";
  renderModels(); dirty();
}
$("model-add").addEventListener("click", addModel);
$("model-input").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addModel(); } });

function settingsError(msg) { $("settings-error").textContent = msg; $("settings-error").hidden = !msg; if (msg) $("settings-ok").hidden = true; }
function dirty() { $("settings-ok").hidden = true; settingsError(""); }
$("key-input").addEventListener("input", dirty);

async function putSettings(body) {
  const r = await fetch("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" },
                                           body: JSON.stringify({ ...body, lang: window.I18N.lang }) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : t("set.save_failed", { status: r.status }));
  return data;
}

function showSettings(st) {
  defaultModel = st.default_model; draftModels = [...st.models]; draftModel = st.model;
  renderKey(st); renderModels(); applyLlm(st); renderLangSeg();
}

// Language choice, also offered once on first visit (see i18n.js).
function renderLangSeg() {
  $("lang-seg").innerHTML = window.I18N.langs.map((l) =>
    `<button type="button" role="radio" aria-checked="${l === window.I18N.lang}" data-lang="${l}" lang="${l}"
       class="${l === window.I18N.lang ? "on" : ""}">${esc(window.I18N.names[l])}</button>`).join("");
}
$("lang-seg").addEventListener("click", (e) => {
  const b = e.target.closest("[data-lang]"); if (b) window.I18N.setLang(b.dataset.lang);
});

async function openSettings() {
  settingsError(""); $("settings-ok").hidden = true; $("key-input").value = ""; $("model-input").value = "";
  $("settings").hidden = false; $("settings").scrollTop = 0; window.plumbBody?.pause(true);
  try { showSettings(await fetch("/api/settings").then((r) => r.json())); }
  catch { settingsError(t("set.load_failed")); renderLangSeg(); }
  $("key-input").focus();
}
function closeSettings() {
  $("settings").hidden = true; $("key-input").value = "";
  if ($("sheet").hidden) window.plumbBody?.pause(false);
  $("open-settings").focus();
}
$("open-settings").addEventListener("click", openSettings);
$("llm-settings").addEventListener("click", (e) => { e.preventDefault(); openSettings(); });
$("close-settings").addEventListener("click", closeSettings);
addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("settings").hidden) { e.stopImmediatePropagation(); closeSettings(); } }, true);

$("key-clear").addEventListener("click", async () => {
  try { showSettings(await putSettings({ clear_key: true })); $("settings-ok").textContent = t("set.key_removed"); $("settings-ok").hidden = false; }
  catch (err) { settingsError(err.message); }
});

$("settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if ($("model-input").value.trim()) addModel();
  const body = { models: draftModels, model: draftModel };
  const key = $("key-input").value.trim();
  if (key) body.api_key = key;
  $("settings-save").disabled = true;
  try {
    const st = await putSettings(body);
    $("key-input").value = ""; showSettings(st);
    $("settings-ok").textContent = t("set.saved"); $("settings-ok").hidden = false;
  } catch (err) { settingsError(err.message); }
  finally { $("settings-save").disabled = false; }
});

// ---------- coach chat about the open set ----------
// The server sends the AI this set's measurements only. Replies are shown as plain text (escaped).

async function loadChat(jobId) {
  chat = { job: jobId, messages: [], available: false, busy: false };
  $("coach-err").hidden = true; $("coach-input").value = "";
  renderChat();
  try {
    const r = await fetch(`/api/jobs/${jobId}/chat`).then((r) => r.json());
    if (chat.job !== jobId) return;                 // another set was opened meanwhile
    Object.assign(chat, { messages: r.messages || [], available: !!r.available, model: r.model });
  } catch { /* keep it empty */ }
  renderChat();
}
function renderChat() {
  const log = $("coach-log"), empty = !chat.messages.length;
  log.innerHTML = chat.messages.map((m) => `
    <div class="msg ${m.role === "user" ? "me" : "ai"}"><span class="who">${esc(t(m.role === "user" ? "coach.you" : "coach.coach"))}</span>
      ${m.role === "user" ? `<p>${esc(m.content)}</p>` : `<div class="md">${window.mdLite(m.content)}</div>`}${m.cut_short ? `<p class="dim cut">${esc(t("coach.cut"))}</p>` : ""}</div>`).join("") +
    (chat.busy ? `<div class="msg ai pending"><span class="who">${esc(t("coach.coach"))}</span><p>${esc(t("coach.thinking"))}</p></div>` : "");
  log.hidden = empty && !chat.busy;
  $("coach-starters").hidden = !empty || !chat.available || chat.busy;
  $("coach-form").hidden = !chat.available;
  $("coach-off").hidden = chat.available;
  $("coach-send").disabled = chat.busy;
  $("coach-clear").hidden = empty || chat.busy;
  $("coach-model").textContent = chat.available && chat.model ? t("coach.model", { model: chat.model }) : "";
  log.scrollTop = log.scrollHeight;
}
async function sendChat(text) {
  text = text.trim();
  if (!text || chat.busy || !chat.job) return;
  const job = chat.job;
  chat.busy = true; $("coach-err").hidden = true;
  chat.messages = chat.messages.concat({ role: "user", content: text });   // shown at once, saved by the server on success
  $("coach-input").value = "";
  renderChat();
  try {
    const res = await fetch(`/api/jobs/${job}/chat`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, lang: window.I18N.lang }) });
    const body = await res.json().catch(() => ({}));
    if (chat.job !== job) return;
    if (!res.ok) {
      chat.messages = chat.messages.slice(0, -1);
      $("coach-input").value = text;                 // give the question back so it isn't lost
      const why = body.detail;
      throw new Error(WHY[why] ? t("coach.failed", { why: t(WHY[why]) }) : t("coach.err_" + why) !== "coach.err_" + why ? t("coach.err_" + why) : t("coach.failed", { why: why || res.status }));
    }
    chat.messages = body.messages;
  } catch (err) {
    $("coach-err").textContent = err.message; $("coach-err").hidden = false;
  } finally {
    if (chat.job === job) { chat.busy = false; renderChat(); }
  }
}
$("coach-form").addEventListener("submit", (e) => { e.preventDefault(); sendChat($("coach-input").value); });
$("coach-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat($("coach-input").value); }
});
$("coach-starters").addEventListener("click", (e) => { const b = e.target.closest("[data-q]"); if (b) sendChat(t(b.dataset.q)); });
$("coach-key").addEventListener("click", openSettings);
$("coach-clear").addEventListener("click", async () => {
  if (!chat.job || chat.busy || !confirm(t("coach.clear_q"))) return;
  try { await fetch(`/api/jobs/${chat.job}/chat`, { method: "DELETE" }); chat.messages = []; renderChat(); } catch { /* ignore */ }
});

// ---------- language switch: redraw everything built in script ----------
addEventListener("langchange", () => {
  renderChat(); renderCount();
  renderLifts(); renderLiftChips(); renderList();
  if (lastSettings) { applyLlm(lastSettings); if (!$("settings").hidden) { renderKey(lastSettings); renderModels(); } }
  renderLangSeg();
  if (progKey && !$("progress").hidden) $("progress-title").textContent = t(progKey);
  if (!$("submit").disabled || file === null) $("submit-label").textContent = t("submit");
  if (lastResult && !$("sheet").hidden) { renderResultText(lastResult); refreshNotes(); }
  if (!$("settings-ok").hidden) $("settings-ok").hidden = true;
});

// ---------- boot ----------
$("submit-label").textContent = t("submit");
loadExercises();
window.I18N.detect();
loadRecent();
const jobParam = new URLSearchParams(location.search).get("job");
if (jobParam && /^[0-9a-f]{32}$/.test(jobParam)) startProgress(jobParam, "");
