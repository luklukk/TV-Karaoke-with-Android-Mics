"use strict";
const $ = (s) => document.querySelector(s);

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
const themeBtn = $("#themeBtn");
const themesBox = $("#themes");
const stage = $(".stage");

let themes = [];
let themeIndex = 0;
let drawArt = null;
let clock = 0; // seconds of character movement, slower while muted
let flow = 0; // seconds of background drift, faster while singing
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
  const t = themes[idx];
  localStorage.roommicTheme = t.id;
  document.documentElement.style.setProperty("--accent", t.primary);
  document.documentElement.style.setProperty("--accent2", t.secondary);
  document.querySelectorAll(".themeChip").forEach((chip, i) => {
    chip.classList.toggle("active", i === idx);
    chip.setAttribute("aria-pressed", String(i === idx));
  });
}

function setThemesOpen(open) {
  themesBox.classList.toggle("open", open);
  themeBtn.setAttribute("aria-expanded", String(open));
}
themeBtn.onclick = () => setThemesOpen(!themesBox.classList.contains("open"));

// The artwork is decoration: singing still works if it fails to load.
async function loadThemes() {
  const response = await fetch("/mic-themes.json");
  if (!response.ok) throw new Error(`Mic themes: HTTP ${response.status}`);
  const art = await response.json();
  themes = art.themes;
  themes.forEach((t, idx) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "themeChip";
    chip.title = t.name;
    chip.setAttribute("aria-label", `${t.name} mic`);
    chip.textContent = t.emoji;
    chip.onclick = () => {
      applyTheme(idx);
      setThemesOpen(false);
    };
    themesBox.append(chip);
  });
  applyTheme(Math.max(0, themes.findIndex((t) => t.id === localStorage.roommicTheme)));
  drawArt = MicArt.create(ctx, art);
  requestAnimationFrame(drawMic);
}
loadThemes().catch((err) => console.error(err));

// Pre-fill room code from QR URL fragment (#K7P-4M9)
if (location.hash.length > 1) {
  try {
    codeInput.value = decodeURIComponent(location.hash.slice(1)).trim().toUpperCase();
  } catch { showError("Invalid link. Enter the code from the mixer."); }
}

function showError(msg) {
  errorBox.textContent = msg || "";
  errorBox.hidden = !msg;
}

function setUiStage(onStage) {
  connected = onStage;
  joinCard.hidden = onStage;
  liveControls.hidden = !onStage;
  pills.hidden = !onStage;
  stage.classList.toggle("live", onStage);
  setThemesOpen(false);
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

const calmMotion = matchMedia("(prefers-reduced-motion: reduce)");

function drawMic(now) {
  requestAnimationFrame(drawMic);
  const dt = Math.min(0.064, Math.max(0.001, (now - lastFrame) / 1000));
  lastFrame = now;

  const glowing = !connected || live;
  const goal = !connected ? 0.3 : live ? targetLevel : 0;
  const attack = goal > smoothLevel ? 18 : 7;
  smoothLevel += (goal - smoothLevel) * (1 - Math.exp(-attack * dt));
  if (smoothLevel < 0.002) smoothLevel = 0;
  clipFlash = Math.max(0, clipFlash - dt * 2.8);
  clipNote.textContent = now < clipUntil ? "Too loud · hold mic slightly farther" : "";

  const pace = (glowing ? 1 : 0.45) * (calmMotion.matches ? 0.25 : 1);
  clock += dt * pace;
  flow += dt * pace * (1 + smoothLevel * 2.5);

  if (!canvas.clientWidth) return; // Hidden behind the mixer tab
  // Two pixels per point is sharp enough and keeps this thread free to forward audio.
  const ratio = Math.min(2, devicePixelRatio || 1);
  const width = Math.round(canvas.clientWidth * ratio);
  const height = Math.round(canvas.clientHeight * ratio);
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  drawArt(themeIndex, {
    live: glowing,
    level: smoothLevel,
    clip: calmMotion.matches ? 0 : clipFlash,
    clock,
    flow,
  }, width, height);
}
