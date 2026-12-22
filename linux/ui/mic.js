"use strict";
const $ = (s) => document.querySelector(s);

const THEMES = [
  { name: "Mint", primary: [77, 242, 194], secondary: [41, 198, 246] },
  { name: "Pink", primary: [255, 86, 206], secondary: [255, 114, 133] },
  { name: "Gold", primary: [255, 209, 92], secondary: [255, 134, 66] },
  { name: "Violet", primary: [166, 120, 255], secondary: [76, 201, 240] },
];

const rgb = (c, a = 1) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
const blend = (a, b, t) => [
  Math.round(a[0] + (b[0] - a[0]) * t),
  Math.round(a[1] + (b[1] - a[1]) * t),
  Math.round(a[2] + (b[2] - a[2]) * t),
];

const canvas = $("#micCanvas");
const ctx = canvas.getContext("2d");
const pills = $("#pills");
const airPill = $("#airPill");
const netPill = $("#netPill");
const clipNote = $("#clipNote");
const errorBox = $("#errorBox");
const joinCard = $("#joinCard");
const codeInput = $("#codeInput");
const grabBtn = $("#grabBtn");
const liveControls = $("#liveControls");
const toggleBtn = $("#toggleBtn");
const gainRange = $("#gainRange");
const gainVal = $("#gainVal");
const settingsBtn = $("#settingsBtn");
const micSettings = $("#micSettings");
const leaveBtn = $("#leaveBtn");

let themeIndex = Number(localStorage.roommicTheme || 0) % THEMES.length;
let connected = false;
let live = false;
let targetLevel = 0.35;
let smoothLevel = 0;
let clipFlash = 0;
let clipUntil = 0;
let lastFrame = performance.now();

let ws = null;
let audioCtx = null;
let mediaStream = null;
let workletNode = null;
let wakeLock = null;
let pingTimer = null;
let generation = 0;

function applyTheme(idx) {
  themeIndex = idx;
  localStorage.roommicTheme = String(idx);
  const t = THEMES[idx];
  document.documentElement.style.setProperty("--accent", rgb(t.primary));
  document.documentElement.style.setProperty("--accent2", rgb(t.secondary));
  document.querySelectorAll(".dot").forEach((d, i) => d.classList.toggle("active", i === idx));
}

// Build neon glow color dots
const themesBox = $("#themes");
THEMES.forEach((t, idx) => {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "dot";
  b.title = `${t.name} glow`;
  b.setAttribute("aria-label", `${t.name} mic color`);
  b.style.background = rgb(t.primary);
  b.onclick = () => applyTheme(idx);
  themesBox.append(b);
});
applyTheme(themeIndex);

// Pre-fill room code from QR URL fragment (#K7P-4M9)
if (location.hash.length > 1) {
  try {
    codeInput.value = decodeURIComponent(location.hash.slice(1)).trim().toUpperCase();
  } catch { showError("Invalid link. Enter the code from the mixer."); }
}
canvas.classList.add("preview");

function showError(msg) {
  errorBox.textContent = msg || "";
  errorBox.hidden = !msg;
}

function setUiStage(onStage) {
  connected = onStage;
  joinCard.hidden = onStage;
  liveControls.hidden = !onStage;
  pills.hidden = !onStage;
  canvas.classList.toggle("preview", !onStage);
  if (!onStage) {
    live = false;
    targetLevel = 0.35;
    clipNote.textContent = "";
    netPill.textContent = "Connecting…";
    netPill.classList.remove("ok");
    micSettings.hidden = true;
    settingsBtn.setAttribute("aria-expanded", "false");
  } else {
    updateMuteUi();
  }
}

function updateMuteUi() {
  if (live) {
    airPill.textContent = "● ON AIR";
    airPill.className = "pill live";
    toggleBtn.textContent = "MUTE MIC";
    toggleBtn.classList.add("is-live");
  } else {
    airPill.textContent = "● MUTED";
    airPill.className = "pill muted";
    toggleBtn.textContent = "TAP TO SING";
    toggleBtn.classList.remove("is-live");
    targetLevel = 0;
  }
  workletNode?.port.postMessage({ muted: !live });
}

function toggleMute() {
  if (!connected) return;
  live = !live;
  updateMuteUi();
  navigator.vibrate?.(12);
}

toggleBtn.onclick = toggleMute;
canvas.onclick = toggleMute;
canvas.onkeydown = (e) => {
  if (e.key === " " || e.key === "Enter") {
    e.preventDefault();
    toggleMute();
  }
};

gainRange.oninput = () => {
  const pct = Number(gainRange.value);
  gainVal.textContent = `${pct}%`;
  workletNode?.port.postMessage({ gain: pct / 100 });
};

settingsBtn.onclick = () => {
  const open = micSettings.hidden;
  micSettings.hidden = !open;
  settingsBtn.setAttribute("aria-expanded", String(open));
};

async function acquireWakeLock(id) {
  try {
    if ("wakeLock" in navigator) {
      const lock = await navigator.wakeLock.request("screen");
      if (id === generation) wakeLock = lock;
      else await lock.release();
    }
  } catch { /* optional */ }
}

function cleanup(reason) {
  ++generation;
  if (pingTimer) clearInterval(pingTimer);
  pingTimer = null;
  if (ws) {
    try { ws.close(); } catch { /* ignore */ }
    ws = null;
  }
  if (workletNode) {
    workletNode.port.onmessage = null;
    try { workletNode.disconnect(); } catch { /* ignore */ }
    workletNode = null;
  }
  if (mediaStream) {
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
  }
  if (audioCtx) {
    audioCtx.close().catch(() => {});
    audioCtx = null;
  }
  if (wakeLock) {
    wakeLock.release().catch(() => {});
    wakeLock = null;
  }
  grabBtn.disabled = false;
  grabBtn.textContent = "Grab the Mic";
  setUiStage(false);
  if (reason) showError(reason);
}

leaveBtn.onclick = () => cleanup("");

window.addEventListener("pagehide", () => cleanup(""));

async function joinStage() {
  if (connected || grabBtn.disabled) return;
  const id = ++generation;
  showError("");
  const code = codeInput.value.trim();
  if (code.replace(/[\s\-:]+/g, "").length < 4) {
    showError("Enter the 6-character room code shown on the host screen.");
    codeInput.focus();
    return;
  }
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    showError("Microphone requires HTTPS. Open this page with https:// and accept the local certificate.");
    return;
  }

  grabBtn.disabled = true;
  grabBtn.textContent = "Connecting…";

  try {
    // Create AudioContext synchronously inside click gesture for iOS Safari compatibility
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    audioCtx = new AudioCtx({ sampleRate: 48000, latencyHint: "interactive" });
    await audioCtx.resume();
    if (id !== generation) return;
    if (!audioCtx.audioWorklet) {
      throw new Error("This browser does not support low-latency AudioWorklet.");
    }

    // Join first, so the boss gets the mixer even if this device has no working mic.
    const token = await window.RoomMicBoss.join(code);
    if (id !== generation) return;

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: false,
        noiseSuppression: false,
        autoGainControl: false,
      },
      video: false,
    });

    if (id !== generation) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    mediaStream = stream;
    for (const track of stream.getTracks()) {
      track.onended = () => {
        if (id === generation) cleanup("Microphone disconnected. Rejoin to sing.");
      };
    }
    await audioCtx.audioWorklet.addModule("/mic-worklet.js");
    if (id !== generation) return;

    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${proto}//${location.host}/mic-ws`);
    socket.binaryType = "arraybuffer";
    ws = socket;

    const authResult = await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error("Connection timed out")), 5000);
      socket.onopen = () => socket.send(JSON.stringify({ code, token }));
      socket.onerror = () => {
        clearTimeout(timeout);
        reject(new Error("Could not connect to stage WebSocket."));
      };
      socket.onclose = () => {
        clearTimeout(timeout);
        reject(new Error("Stage closed the connection."));
      };
      socket.onmessage = (ev) => {
        clearTimeout(timeout);
        try {
          resolve(JSON.parse(String(ev.data)));
        } catch {
          reject(new Error("Invalid stage handshake."));
        }
      };
    });

    if (id !== generation) return;
    if (!authResult.ok) {
      throw new Error(authResult.error || "Wrong room code");
    }

    const frames = authResult.frames || 96;
    const source = audioCtx.createMediaStreamSource(mediaStream);
    workletNode = new AudioWorkletNode(audioCtx, "roommic-capture", {
      numberOfInputs: 1,
      numberOfOutputs: 0,
      processorOptions: { frames },
    });
    workletNode.port.postMessage({ muted: true, gain: Number(gainRange.value) / 100 });
    workletNode.port.onmessage = (ev) => {
      if (id !== generation) return;
      const msg = ev.data;
      if (msg.type === "pcm") {
        if (ws && ws.readyState === WebSocket.OPEN && ws.bufferedAmount < 4096) {
          ws.send(msg.buf);
        }
      } else if (msg.type === "meter") {
        const db = 20 * Math.log10(Math.max(1, msg.peak) / 32768);
        targetLevel = live ? Math.max(0, Math.min(1, (db + 54) / 54)) : 0;
        if (msg.clip) {
          clipFlash = 1;
          clipUntil = performance.now() + 900;
        }
      }
    };
    source.connect(workletNode);

    let lastReply = performance.now();
    socket.onmessage = (ev) => {
      if (id !== generation) return;
      if (typeof ev.data === "string") {
        // The role can pass to this phone when the boss is gone.
        window.RoomMicBoss.set(Boolean(JSON.parse(ev.data).boss));
      }
      if (ev.data instanceof ArrayBuffer && ev.data.byteLength === 8) {
        lastReply = performance.now();
        const sent = new Float64Array(ev.data)[0];
        const rtt = Math.max(0, Math.round(performance.now() - sent));
        netPill.textContent = `RTT · ${rtt} ms`;
        netPill.classList.add("ok");
      }
    };
    socket.onclose = () => {
      if (id === generation) cleanup("Disconnected from stage. Tap Grab the Mic to rejoin.");
    };

    const sendPing = () => {
      if (id !== generation) return;
      if (performance.now() - lastReply > 5000) {
        cleanup("No reply from the receiver. Check Wi-Fi and rejoin.");
        return;
      }
      if (ws && ws.readyState === WebSocket.OPEN) {
        const buf = new Float64Array([performance.now()]);
        ws.send(buf.buffer);
      }
    };
    sendPing();
    pingTimer = setInterval(sendPing, 1200);

    live = false;
    setUiStage(true);
    acquireWakeLock(id);
  } catch (err) {
    if (id === generation) cleanup(err?.message || "Could not start microphone");
  }
}

grabBtn.onclick = joinStage;
codeInput.onkeydown = (e) => {
  if (e.key === "Enter") joinStage();
};

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && connected) acquireWakeLock();
});

// Animated reactive neon karaoke stage microphone renderer
function drawMic(now) {
  const dt = Math.min(0.064, Math.max(0.001, (now - lastFrame) / 1000));
  lastFrame = now;

  const isGlowing = !connected || live;
  const goal = !connected ? 0.32 : live ? targetLevel : 0;
  const attack = goal > smoothLevel ? 18 : 7;
  smoothLevel += (goal - smoothLevel) * (1 - Math.exp(-attack * dt));
  if (smoothLevel < 0.002) smoothLevel = 0;
  clipFlash = Math.max(0, clipFlash - dt * 2.8);
  clipNote.textContent = now < clipUntil ? "Too loud · hold mic slightly farther" : "";

  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const cx = w * 0.5;
  const scale = Math.min(w / 260, h / 320);
  const headCy = h * 0.37;
  const headR = 60 * scale;
  const theme = THEMES[themeIndex];
  const mutedCol = [120, 134, 158];
  const clipCol = [255, 86, 86];
  const active = !isGlowing
    ? mutedCol
    : clipFlash > 0.1
    ? blend(theme.primary, clipCol, clipFlash)
    : blend(theme.primary, theme.secondary, Math.min(1, smoothLevel * 0.85));
  const t = (now % 60000) / 1000;

  // 1. Radial spotlight halo
  const haloR = headR * (1.55 + (isGlowing ? 0.2 * Math.sin(t * 2.4) + smoothLevel * 0.95 : 0));
  const haloAlpha = isGlowing ? Math.min(0.84, 0.34 + smoothLevel * 0.5) : 0.14;
  const halo = ctx.createRadialGradient(cx, headCy, haloR * 0.12, cx, headCy, haloR);
  halo.addColorStop(0, rgb(active, haloAlpha));
  halo.addColorStop(0.6, rgb(theme.secondary, haloAlpha * 0.32));
  halo.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = halo;
  ctx.beginPath();
  ctx.arc(cx, headCy, haloR, 0, Math.PI * 2);
  ctx.fill();

  // 2. Pulse rings + 32 radial neon rays
  ctx.lineCap = "round";
  if (isGlowing) {
    for (let r = 0; r < 3; r++) {
      const phase = (t * 0.72 + r / 3) % 1;
      const rr = headR * (1.08 + phase * (0.65 + smoothLevel * 0.75));
      const a = (1 - phase) * (0.16 + smoothLevel * 0.56);
      ctx.strokeStyle = rgb(r % 2 === 0 ? active : theme.secondary, a);
      ctx.lineWidth = (2.2 + smoothLevel * 2.4) * scale;
      ctx.beginPath();
      ctx.arc(cx, headCy, rr, 0, Math.PI * 2);
      ctx.stroke();
    }
    const bars = 32;
    for (let i = 0; i < bars; i++) {
      const ang = ((-215 + (250 * i) / (bars - 1)) * Math.PI) / 180;
      const wave = 0.55 + 0.45 * Math.sin(t * 7.5 + i * 0.72) * Math.cos(t * 3.1 - i * 0.31);
      const len = (6 + smoothLevel * 38 * wave + 3.5 * (0.5 + 0.5 * Math.sin(t * 3 + i))) * scale;
      const r0 = headR * 1.14;
      const r1 = r0 + len;
      const col = clipFlash > 0.15 ? clipCol : blend(theme.primary, theme.secondary, i / (bars - 1));
      ctx.strokeStyle = rgb(col, Math.min(1, 0.48 + smoothLevel * 0.52));
      ctx.lineWidth = 3.2 * scale;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(ang) * r0, headCy + Math.sin(ang) * r0);
      ctx.lineTo(cx + Math.cos(ang) * r1, headCy + Math.sin(ang) * r1);
      ctx.stroke();
    }
  } else {
    ctx.strokeStyle = "rgba(255,118,111,0.35)";
    ctx.lineWidth = 2.4 * scale;
    ctx.beginPath();
    ctx.arc(cx, headCy, headR * 1.18, 0, Math.PI * 2);
    ctx.stroke();
  }

  // 3. Tapered metallic handle
  const neckY = headCy + headR * 0.8;
  const baseY = headCy + headR * 2.95;
  const topW = 24 * scale;
  const botW = 15 * scale;
  const bodyGrad = ctx.createLinearGradient(cx - topW, neckY, cx + topW, neckY);
  bodyGrad.addColorStop(0, "#181e2c");
  bodyGrad.addColorStop(0.34, "#3e4a62");
  bodyGrad.addColorStop(0.72, "#222a3a");
  bodyGrad.addColorStop(1, "#10141f");
  ctx.fillStyle = bodyGrad;
  ctx.beginPath();
  ctx.moveTo(cx - topW, neckY);
  ctx.lineTo(cx + topW, neckY);
  ctx.lineTo(cx + botW, baseY - 10 * scale);
  ctx.quadraticCurveTo(cx, baseY + 6 * scale, cx - botW, baseY - 10 * scale);
  ctx.closePath();
  ctx.fill();

  // Collar
  ctx.fillStyle = "#56647c";
  ctx.beginPath();
  ctx.roundRect(cx - topW * 1.08, neckY - 4 * scale, topW * 2.16, 13 * scale, 5 * scale);
  ctx.fill();

  // Power switch LED
  const ledY = neckY + 34 * scale;
  ctx.fillStyle = "#0e121c";
  ctx.beginPath();
  ctx.roundRect(cx - 5.5 * scale, ledY - 12 * scale, 11 * scale, 24 * scale, 5.5 * scale);
  ctx.fill();
  ctx.fillStyle = isGlowing ? rgb(active) : "#ff6666";
  ctx.beginPath();
  ctx.arc(cx, ledY + (isGlowing ? -4.5 : 4.5) * scale, 3.8 * scale, 0, Math.PI * 2);
  ctx.fill();

  // 4. Ball-head mesh grille
  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, headCy, headR, 0, Math.PI * 2);
  ctx.clip();

  const sphere = ctx.createRadialGradient(
    cx - headR * 0.32, headCy - headR * 0.34, headR * 0.08,
    cx, headCy, headR * 1.45
  );
  sphere.addColorStop(0, "#9aa8c0");
  sphere.addColorStop(0.55, "#404b60");
  sphere.addColorStop(1, "#181e2c");
  ctx.fillStyle = sphere;
  ctx.fillRect(cx - headR, headCy - headR, headR * 2, headR * 2);

  if (isGlowing) {
    const inner = ctx.createRadialGradient(cx, headCy, 2, cx, headCy, headR * 0.9);
    inner.addColorStop(0, rgb(active, 0.22 + smoothLevel * 0.34));
    inner.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = inner;
    ctx.fillRect(cx - headR, headCy - headR, headR * 2, headR * 2);
  }

  ctx.strokeStyle = "rgba(12,16,26,0.38)";
  ctx.lineWidth = 2 * scale;
  const step = 10.5 * scale;
  for (let d = -headR * 2; d <= headR * 2; d += step) {
    ctx.beginPath();
    ctx.moveTo(cx - headR + d, headCy - headR);
    ctx.lineTo(cx + headR + d, headCy + headR);
    ctx.moveTo(cx - headR + d, headCy + headR);
    ctx.lineTo(cx + headR + d, headCy - headR);
    ctx.stroke();
  }

  // Glowing equator band
  const bandGrad = ctx.createLinearGradient(cx - headR, headCy, cx + headR, headCy);
  bandGrad.addColorStop(0, rgb(active, 0.7));
  bandGrad.addColorStop(0.35, rgb(active, 1));
  bandGrad.addColorStop(0.7, rgb(isGlowing ? theme.secondary : mutedCol, 0.85));
  bandGrad.addColorStop(1, rgb(active, 0.65));
  ctx.fillStyle = bandGrad;
  ctx.fillRect(cx - headR - 4, headCy - 6.5 * scale, headR * 2 + 8, 13 * scale);
  ctx.restore();

  // Rim + mute slash
  ctx.strokeStyle = rgb(active, isGlowing ? 0.88 : 0.45);
  ctx.lineWidth = 2.6 * scale;
  ctx.beginPath();
  ctx.arc(cx, headCy, headR, 0, Math.PI * 2);
  ctx.stroke();

  if (!isGlowing) {
    const s = headR * 0.68;
    ctx.strokeStyle = "rgba(255,110,110,0.85)";
    ctx.lineWidth = 5.5 * scale;
    ctx.beginPath();
    ctx.moveTo(cx - s, headCy - s);
    ctx.lineTo(cx + s, headCy + s);
    ctx.stroke();
  }

  requestAnimationFrame(drawMic);
}

requestAnimationFrame(drawMic);
