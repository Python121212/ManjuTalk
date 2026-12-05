/* ManjuTalk studio front-end. Plain JS, no build step. */
const $ = (id) => document.getElementById(id);

const state = {
  catalogue: null,
  voice: "anzu",
  style: "neutral",
  playing: false,
  audio: null,
  pitchData: null,
  charts: null,
  scrub: 0,
};

async function boot() {
  bindSymbols();
  bindControls();
  try {
    const res = await fetch("/api/health");
    const h = await res.json();
    setStatus(`エンジン稼働中 · v${h.version} · ${h.sample_rate / 1000}kHz`);
  } catch (e) {
    setStatus("エンジンに接続できません", true);
  }
  try {
    const res = await fetch("/api/catalogue");
    state.catalogue = await res.json();
    renderVoices();
    renderStyles();
  } catch (e) {
    console.error(e);
  }
  drawEmpty();
}

function setStatus(text, isErr = false) {
  const el = $("status");
  el.textContent = text;
  el.classList.toggle("err", isErr);
}

function bindSymbols() {
  document.querySelectorAll(".symbols button").forEach((b) => {
    b.addEventListener("click", () => {
      const ta = $("text");
      const ins = b.dataset.ins;
      const start = ta.selectionStart ?? ta.value.length;
      const end = ta.selectionEnd ?? ta.value.length;
      ta.value = ta.value.slice(0, start) + ins + ta.value.slice(end);
      ta.focus();
      ta.selectionStart = ta.selectionEnd = start + ins.length;
    });
  });
}

function bindControls() {
  $("voice").addEventListener("change", (e) => {
    state.voice = e.target.value;
    const v = state.catalogue?.voices.find((x) => x.id === state.voice);
    $("voice-desc").textContent = v ? v.description : "";
  });
  $("play").addEventListener("click", play);
  $("download").disabled = true;
  $("text").addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); play(); }
  });
  $("stop").addEventListener("click", stop);
  $("download").addEventListener("click", download);
  const pair = [
    ["speed", "speed-out", 2], ["pitch", "pitch-out", 2],
    ["intonation", "intonation-out", 2], ["volume", "volume-out", 2],
    ["breath", "breath-out", 2],
  ];
  pair.forEach(([id, out]) => {
    $(id).addEventListener("input", (e) => {
      $(out).textContent = Number(e.target.value).toFixed(2);
      $("breath-out").textContent = Number($("breath").value).toFixed(2) === "0.00" ? "自動" : Number($("breath").value).toFixed(2);
    });
  });
  $("text").addEventListener("input", debounce(analyzeText, 350));
  window.addEventListener("resize", debounce(() => drawCharts(), 150));
  const player = $("player");
  player.addEventListener("timeupdate", () => drawCharts());
  ["wave", "pitch"].forEach((id) => {
    $(id).addEventListener("click", (e) => {
      const dur = player.duration;
      if (!dur || !isFinite(dur)) return;
      const rect = e.currentTarget.getBoundingClientRect();
      player.currentTime = Math.min(dur, Math.max(0, ((e.clientX - rect.left) / rect.width) * dur));
      drawCharts();
    });
  });
  $("text").addEventListener("input", debounce(analyzeText, 350));
  analyzeText();
}

function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

function renderVoices() {
  const sel = $("voice");
  sel.innerHTML = "";
  for (const v of state.catalogue.voices) {
    const opt = document.createElement("option");
    opt.value = v.id;
    opt.textContent = `${v.name} — ${v.tags.join(" / ")}`;
    sel.appendChild(opt);
  }
  sel.value = state.voice;
  $("voice-desc").textContent = state.catalogue.voices.find((v) => v.id === state.voice)?.description || "";
}

function renderStyles() {
  const box = $("styles");
  box.innerHTML = "";
  for (const s of state.catalogue.styles) {
    const b = document.createElement("button");
    b.textContent = s.name;
    b.dataset.id = s.id;
    if (s.id === state.style) b.classList.add("on");
    b.addEventListener("click", () => {
      state.style = s.id;
      box.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x.dataset.id === s.id));
      $("style-desc").textContent = s.description;
    });
    box.appendChild(b);
  }
  $("style-desc").textContent = state.catalogue.styles.find((s) => s.id === state.style)?.description || "";
}

function payload() {
  const breath = Number($("breath").value);
  return {
    text: $("text").value,
    voice: state.voice,
    style: state.style,
    speed: Number($("speed").value),
    pitch: Number($("pitch").value),
    intonation: Number($("intonation").value),
    breathiness: breath > 0 ? breath : null,
    volume: Number($("volume").value),
    format: "json",
  };
}

async function analyzeText() {
  const text = $("text").value.trim();
  if (!text) { $("analysis").textContent = "—"; return; }
  try {
    const res = await fetch("/api/analyze", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    const a = await res.json();
    const moraLine = a.moras.map((m) => {
      let s = m.kana || m.phones.join("");
      if (m.accent) s += "^";
      if (m.devoice) s += "_";
      if (m.emphasis) s += "*";
      if (m.pause_after) s += "…";
      return s;
    }).join(" | ");
    $("analysis").textContent =
      `読み: ${a.reading}\n\nモーラ: ${moraLine}\n\n音素: ${a.phones.join(" ")}`;
  } catch (e) { $("analysis").textContent = "解析に失敗しました"; }
}

async function synthesize() {
  $("play").disabled = true;
  setStatus("合成中…");
  const t0 = performance.now();
  const res = await fetch("/api/synthesize", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload()),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    setStatus(err.error || "合成に失敗しました", true);
    $("play").disabled = false;
    throw new Error("synthesis failed");
  }
  const data = await res.json();
  const ms = Math.round(performance.now() - t0);
  setStatus(`合成完了 · ${data.duration.toFixed(2)}s を ${ms}ms で生成`);
  $("timing").textContent = `RTF ${(ms / 1000 / data.duration).toFixed(2)}`;
  state.pitchData = data.pitch || { t: [], f0: [] };
  const bin = atob(data.audio_base64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  state.audio = new Blob([bytes], { type: "audio/wav" });
  state.charts = { waveform: data.waveform, f0: data.f0, phones: data.phones.slice() };
  $("duration").textContent = `${data.duration.toFixed(2)} 秒 / ${data.phones.length} 音素`;
  $("download").disabled = false;
  const dur = data.duration || 1;
  data.phones.forEach((ph) => { ph.t /= dur; });
  return data;
}

async function play() {
  stop();
  try {
    await synthesize();
  } catch (e) { return; }
  const player = $("player");
  player.src = URL.createObjectURL(state.audio);
  player.play();
  $("play").disabled = false;
}

function stop() {
  const p = $("player");
  p.pause();
  p.currentTime = 0;
}

function download() {
  if (!state.audio) return;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(state.audio);
  a.download = "manjutalk.wav";
  a.click();
}

// ---------------- charts ----------------
function fit(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth || 600;
  const h = Number(canvas.getAttribute("height")) || 100;
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  return { ctx, w, h };
}

function drawEmpty() {
  for (const id of ["wave", "pitch"]) {
    const c = $(id);
    const { ctx, w, h } = fit(c);
    ctx.fillStyle = "#14101b"; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = "#4a405c"; ctx.font = "12px system-ui";
    ctx.fillText(id === "wave" ? "▶ 再生すると波形が表示されます" : "", 12, h / 2);
  }
}

function drawCharts() {
  const c = state.charts;
  if (!c) return drawEmpty();
  drawWave(c);
  drawPitch(c);
}

function drawWave(d) {
  const { ctx, w, h } = fit($("wave"));
  ctx.fillStyle = "#14101b"; ctx.fillRect(0, 0, w, h);
  const peaks = d.waveform || [];
  const mid = h / 2;
  ctx.strokeStyle = "rgba(255,180,84,.85)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let i = 0; i < peaks.length; i++) {
    const x = (i / peaks.length) * w;
    const amp = peaks[i] * (h / 2 - 4);
    ctx.moveTo(x, mid - amp);
    ctx.lineTo(x, mid + amp);
  }
  ctx.stroke();
  const player = $("player");
  if (player.duration && isFinite(player.duration)) {
    const px = (player.currentTime / player.duration) * w;
    ctx.strokeStyle = "rgba(126,224,184,.8)";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, h); ctx.stroke();
  }
}

function drawPitch(d) {
  const { ctx, w, h } = fit($("pitch"));
  ctx.fillStyle = "#14101b"; ctx.fillRect(0, 0, w, h);
  const f0 = d.f0 || [];
  if (!f0.length) return;
  const valid = f0.filter((v) => v > 0);
  const lo = Math.min(...valid) * 0.9, hi = Math.max(...valid) * 1.1;
  const x = (i) => (i / (f0.length - 1)) * w;
  if (f0.length < 2) return;
  const y = (v) => h - ((v - lo) / (hi - lo || 1)) * (h - 18) - 9;

  // pitch curve
  ctx.strokeStyle = "#ff9ad0";
  ctx.lineWidth = 2;
  ctx.beginPath();
  f0.forEach((v, i) => { i ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(i), y(v)); });
  ctx.stroke();

  // playhead
  const player = $("player");
  if (player.duration && isFinite(player.duration)) {
    const px = (player.currentTime / player.duration) * w;
    ctx.strokeStyle = "rgba(126,224,184,.9)";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, h); ctx.stroke();
  }

  // phone boundaries
  ctx.strokeStyle = "rgba(120,104,150,.35)";
  ctx.lineWidth = 1;
  for (const p of d.phones) {
    const px = p.t * w;
    ctx.beginPath(); ctx.moveTo(px, h - 14); ctx.lineTo(px, h); ctx.stroke();
  }
}

boot();
