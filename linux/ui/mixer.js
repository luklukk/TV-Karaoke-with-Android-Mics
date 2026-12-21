"use strict";
const $ = selector => document.querySelector(selector);
const native = window.__TAURI__?.core;
const key = native ? null : location.hash.slice(1) || sessionStorage.roommic;
if (key) sessionStorage.roommic = key;
if (!native) history.replaceState(null, "", "/");
const headers = {"X-RoomMic": key || ""};
let session, connection, roomCode, hidden = false, shared = false;
const notice = $("#notice");
const target = $("#target");
const run = $("#run");

// Only LAN launchers advertise this authenticated API. Never send the
// private browser token to the release host.
const serviceButton = $("#serviceButton");
const servicePanel = $("#servicePanel");
const confirmation = $("#confirmRestart");
const checkUpdate = $("#checkUpdate");
const restart = $("#restart");
const recovery = $("#recovery");
let service, reconnecting = false;

async function serviceRequest(path, extra = {}) {
  const response = await fetch("/service/" + path, {
    method: "POST", cache: "no-store",
    headers: {...headers, ...extra},
    signal: AbortSignal.timeout(path === "check" ? 35000 : 3500)
  });
  if (!response.ok) throw Error(String(response.status));
  return response.json();
}

function showService(info) {
  service = info;
  $("#sharedTip").hidden = info.backend !== "pipewire";
  $("#routes").hidden = !(info.onDemand && info.backend === "pipewire");
  if (!$("#routes").hidden) checkRoutes();
  serviceButton.hidden = false;
  serviceButton.textContent = info.managed ? "Service" : "Updates";
  $("#serviceKind").textContent = info.managed ? "RoomMic service" : "Foreground receiver";
  $("#version").textContent = (info.channel === "lan-v" ? "LAN " : "RoomMic ") + info.version;
  if (info.channel === "docker") $("#version").textContent = "Docker · " + info.version;
  restart.hidden = !info.managed;
  restart.disabled = false;
  checkUpdate.disabled = false;
}

async function checkRoutes() {
  const button = $("#checkRoutes"), status = $("#routeStatus"), list = $("#routeList");
  if (!service || button.disabled || $("#routes").hidden) return;
  button.disabled = true;
  list.replaceChildren();
  status.textContent = "Checking host playback links…";
  try {
    const data = await serviceRequest("audio", {"X-RoomMic-Instance": service.instance});
    status.textContent = data.message;
    status.classList.toggle("warn", !data.outputs.some(s => !s.dummy) ||
      data.outputs.some(s => s.dummy && s.clients.length));
    for (const sink of data.outputs) {
      const item = document.createElement("div");
      item.textContent = sink.label + " · " + (sink.clients.join(" + ") || "No active streams");
      list.append(item);
    }
  } catch {
    status.textContent = "Output check unavailable. Retry or check PipeWire on the host.";
  } finally {
    button.disabled = false;
  }
}
$("#checkRoutes").onclick = checkRoutes;

serviceButton.onclick = () => {
  servicePanel.hidden = !servicePanel.hidden;
  serviceButton.setAttribute("aria-expanded", String(!servicePanel.hidden));
};

checkUpdate.onclick = async () => {
  const current = service;
  const result = $("#checkResult");
  const release = $("#release");
  checkUpdate.disabled = true;
  release.hidden = true;
  result.textContent = current.channel === "docker" ? "Checking GitHub main…" : "Checking GitHub for stable releases…";
  try {
    const data = await serviceRequest("check", {"X-RoomMic-Instance": current.instance});
    if (current !== service) return;
    if (current.channel === "docker") {
      result.textContent = data.available ?
        "GitHub main differs (" + data.latest + "). Download the new bundle and run sh roommic up, or pull and rebuild from source." :
        "Running the latest commit on main.";
    } else if (data.available) {
      result.textContent = "Version " + data.latest + " is available. " +
        (current.managed ? "For automatic updates, stop phone senders and close all mixers before the scheduled check." : "");
      release.href = "https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases/tag/" + current.channel + data.latest;
      release.hidden = false;
    } else {
      result.textContent = data.latest ? "Up to date. No newer stable release found." : "No eligible stable releases found.";
    }
  } catch (e) {
    if (current !== service) return;
    result.textContent = e.message === "429" ? "Another check is running. Try again shortly." :
      e.message === "409" ? "The service changed. Reload the mixer." :
      "Update check unavailable. Check the receiver’s internet connection and try again.";
  } finally {
    if (!reconnecting) checkUpdate.disabled = false;
  }
};

restart.onclick = () => confirmation.showModal();
$("#cancelRestart").onclick = () => confirmation.close();
$("#confirmButton").onclick = async () => {
  confirmation.close();
  const current = service;
  restart.disabled = true;
  try {
    await serviceRequest("restart", {
      "X-RoomMic-Instance":current.instance, "X-RoomMic-Confirm":"restart"
    });
    if (current === service) reconnect(current.instance);
  } catch (e) {
    if (reconnecting || current !== service) return;
    restart.disabled = false;
    $("#checkResult").textContent = "Restart not confirmed. Reload the mixer to check the service.";
  }
};

async function reconnect(previous) {
  if (reconnecting) return;
  reconnecting = true;
  confirmation.close();
  connection?.abort();
  run.disabled = restart.disabled = checkUpdate.disabled = true;
  recovery.hidden = false;
  recovery.textContent = "Restarting RoomMic… Waiting for the receiver to reconnect.";
  notice.hidden = true;
  const deadline = Date.now() + 45000;
  while (Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 1200));
    try {
      const info = await serviceRequest("status");
      if (info.instance === previous || info.restarting) continue;
      // Reload the new service's bundled UI. sessionStorage retains the link token.
      sessionStorage.roommicRestart = info.instance;
      location.reload();
      return;
    } catch { /* The server is offline during its restart. Never replay the restart request. */ }
  }
  recovery.textContent = "Could not reconnect. Reload this page or check the receiver logs on the host.";
  reconnecting = false;
  run.disabled = false;
  serviceButton.hidden = servicePanel.hidden = true;
}

async function discoverService() {
  if (native || !key || location.protocol !== "https:") return;
  try {
    const info = await serviceRequest("status");
    showService(info);
    if (info.restarting) return reconnect(info.instance);
    if (sessionStorage.roommicRestart === info.instance) {
      recovery.hidden = false;
      recovery.textContent = info.onDemand ? "Service restarted. Start a new room when ready." : "Service restarted. Pair your phones again using the new room code.";
    }
    sessionStorage.removeItem("roommicRestart");
  } catch { /* Older receivers may not offer service management. */ }
}

// Coalesce slider motion while a previous update is in flight.
const pending = new Map();
let sending = false, ending = false;
async function command(text, name = text) {
  if (!session || ending) return;
  if (text === "q") ending = true;
  if (text === "m" || text === "q") pending.clear();
  pending.set(name, text);
  if (sending) return;
  sending = true;
  try {
    while (pending.size && session) {
      const [id, body] = pending.entries().next().value;
      pending.delete(id);
      if (native) {
        await native.invoke("control", {line:body});
        continue;
      }
      const response = await fetch("/control", {
        method:"POST", body, headers:{...headers, "X-Session":session},
        signal:AbortSignal.timeout(1500)
      });
      if (!response.ok) throw Error();
    }
  } catch {
    notice.textContent = "Control connection lost. Check receiver before restarting.";
    notice.hidden = false;
    connection?.abort();
  } finally {
    sending = false;
  }
}

function strip(i) {
  const master = i === 4;
  const name = master ? "Master" : "Mic " + (i+1);
  const prefix = master ? "" : "c " + (i+1) + " ";
  const el = $("#strip").content.firstElementChild.cloneNode(true);
  const slider = el.querySelector("input");
  const mute = el.querySelector("button");
  const peak = el.querySelector(".values span");
  const value = el.querySelector("b");
  const meter = el.querySelector(".meter div");
  const stats = document.createElement("div");
  $("#stats").append(stats);
  $("#mixer").append(el);
  el.querySelector("h3").textContent = name;
  slider.setAttribute("aria-label", name + " gain percent");
  slider.max = master ? 100 : 150;
  let muted, hold = 0, clipped = 0;
  slider.oninput = () => {
    hold = performance.now() + 350;
    value.textContent = slider.value + "%";
    command((master ? "v " : prefix) + slider.value, name);
  };
  mute.onclick = () => command(prefix + (muted ? "u" : "m"), name + " mute");
  return (c, audio) => {
    const active = Boolean(c?.active);
    el.classList.toggle("on", active);
    el.querySelector("small").textContent = master ? "After limiter" : active ? c.ip : "Waiting for phone";
    muted = Boolean(c?.muted);
    mute.disabled = slider.disabled = !c || (!master && !active);
    const action = muted ? "Unmute" : "Mute";
    if (mute.textContent !== action) mute.textContent = action;
    mute.setAttribute("aria-label", mute.textContent + " " + name);
    mute.classList.toggle("muted", muted);
    if (!c || performance.now() >= hold) {
      slider.value = c?.gain || 0;
      value.textContent = c ? slider.value + "%" : "—";
    }
    const db = active && c.peak ? 20 * Math.log10(c.peak / 32768) : -Infinity;
    meter.style.transform = "scaleY(" + Math.min(1, Math.max(0, -db / 48)) + ")";
    if (active && c.peak >= 32767) clipped = performance.now() + 750;
    const clip = active && performance.now() < clipped;
    peak.classList.toggle("clip", clip);
    peak.textContent = clip ? "CLIP" : db > -80 ? db.toFixed(1) + " dBFS" : "−∞ dBFS";
    el.querySelector("footer").textContent = !active ? "—" : master ?
      audio.burst + " frames / callback" :
      (c.depth/48).toFixed(1) + " ms · " + c.loss.toFixed(1) + "% gaps";
    stats.textContent = active && !master ?
      name + " · " + c.frames/48 + " ms PCM · " + c.jitter.toFixed(2) +
      " ms jitter · " + c.late + " late · " + c.empty + " empty · " + c.full +
      " full · " + c.skipped + " skipped frames · " + c.trim + " ppm trim" +
      (c.effective ? " · " + (c.effective/48).toFixed(1) + " ms effective target" : "") : "";
  };
}
const strips = Array.from({length:5}, (_, i) => strip(i));
const period = $("#period"), periods = $("#periods"), applyAudio = $("#applyAudio");
const adaptive = $("#adaptive"), resultAudio = $("#audioResult");
let geometry = null, applying = false;
function previewAudio() {
  const frames = Number(period.value) * Number(periods.value);
  $("#duration").textContent = frames + " frames · " + (frames / 48).toFixed(2) + " ms";
  applyAudio.disabled = applying || !geometry ||
    (+period.value === geometry.requested && +periods.value === geometry.periods);
}
period.onchange = periods.onchange = previewAudio;
applyAudio.onclick = () => {
  if (applying || !session) return;
  applying = true;
  period.disabled = periods.disabled = applyAudio.disabled = true;
  resultAudio.textContent = "Muting and applying…";
  command("a " + period.value + " " + periods.value, "alsa");
};
adaptive.onchange = () => command("j " + Number(adaptive.checked), "adaptive");

$("#pwAdaptive").onchange = e => command("j " + Number(e.target.checked), "adaptive");

function renderAudio(d) {
  $("#pwJitter").hidden = !(service?.onDemand && d?.backend === "PipeWire");
  $("#pwAdaptive").checked = Boolean(d?.adaptive);
  $("#alsa").hidden = !d || d.backend !== "ALSA" || !d.requested;
  if ($("#alsa").hidden) {
    geometry = null;
    applying = false;
    return;
  }
  adaptive.checked = Boolean(d.adaptive);
  $("#geometry").textContent = d.burst + " frame period · " + d.buffer +
    " frames actual · " + (d.buffer / 48).toFixed(2) + " ms";
  if (!geometry || geometry.revision !== d.revision) {
    geometry = d;
    applying = false;
    period.disabled = periods.disabled = false;
    period.value = String(d.requested);
    periods.value = String(d.periods);
    resultAudio.classList.toggle("warn", Boolean(d.restored));
    resultAudio.textContent = d.restored ? "Device rejected the change. Previous settings restored." :
      d.revision ? "Applied. Check Master before resuming playback." : "";
    previewAudio();
  }
}
function render(d) {
  renderAudio(d);
  const count = d?.channels.filter(c => c.active).length || 0;
  $("#count").textContent = count + " / 4 connected";
  $("#mode").textContent = d?.live ? "Master live" : "Master muted";
  $("#mode").classList.toggle("on", Boolean(d?.live));
  $("#status").textContent = d ? (shared ? "Shared LAN room" : "Receiver running") : "Offline";
  $("#status").classList.toggle("on", Boolean(d));
  $("#output").textContent = d ? (d.backend || "PipeWire") + " · " + d.state : "—";
  $("#panic").disabled = target.disabled = !d;
  if (document.activeElement !== target) target.value = d?.target || "";
  for (let i=0; i<4; i++) strips[i](d?.channels[i], d);
  strips[4](d && {active:true, peak:d.output, gain:d.master, muted:!d.live}, d);
  const delay = d?.delay_us >= 0 ? (d.delay_us/1000).toFixed(2) + " ms" : "unknown";
  $("#audio").textContent = d ? (d.requested ? d.requested + " frames requested" : $("#audio").dataset.request) + " · " + d.burst +
    " frames actual · " + (d.gap_us/1000).toFixed(2) + " ms callback gap · " +
    (d.backend === "ALSA" ? d.buffer + " buffer frames · " + d.xruns + " xruns · " + delay + " ALSA delay" :
      delay + " PipeWire delay") + " · " + d.bad + " rejected packets" : "";
}
const qrBtn = $("#qrBtn");
const qrDialog = $("#qrDialog");
const qrCanvas = $("#qrCanvas");
const qrCodeLabel = $("#qrCodeLabel");
const qrUrl = $("#qrUrl");

function updateQr() {
  if (!roomCode || native || location.protocol !== "https:") {
    qrCanvas.replaceChildren();
    qrCodeLabel.textContent = qrUrl.textContent = "";
    qrBtn.hidden = true;
    return;
  }
  const url = `${location.origin}/mic#${encodeURIComponent(roomCode)}`;
  qrBtn.hidden = false;
  qrCodeLabel.textContent = roomCode;
  qrUrl.textContent = url;
  if (window.RoomMicQR) {
    qrCanvas.replaceChildren(window.RoomMicQR.renderQrSvg(url));
  }
}

qrBtn.onclick = () => {
  updateQr();
  qrDialog.showModal();
};
$("#closeQr").onclick = () => qrDialog.close();

function reveal() {
  $("#code").textContent = !roomCode ? "—" : hidden ? "•••-•••" : roomCode;
  $("#hide").textContent = hidden ? "Show" : "Hide";
}
function receive(msg) {
  if (msg.restarting && service) { reconnect(service.instance); return; }
  if (msg.error) throw Error(msg.error);
  if (msg.session) session = msg.session;
  if (msg.code) {
    shared = Boolean(msg.shared) || (!native && location.protocol === "https:");
    roomCode = msg.code;
    lobby(false);
    reveal();
    updateQr();
    $("#ip").textContent = msg.ip;
    $("#audio").dataset.request = msg.quantum + " frames requested";
  }
  if (msg.channels) {
    render(msg);
    run.disabled = false;
    const stopLabel = service?.onDemand ? "End room" : shared ? "Stop for everyone" : "Stop receiver";
    if (run.textContent !== stopLabel) run.textContent = stopLabel;
  }
  if (native && msg.channels) {
    const title = msg.live ? "RoomMic · Live" : "RoomMic · Muted";
    if (document.title !== title) document.title = title;
  }
}

async function desktopStream() {
  const events = new native.Channel();
  let finish;
  const ended = new Promise(resolve => { finish = resolve; });
  events.onmessage = msg => {
    if (msg.ended) finish(msg);
    else receive(msg);
  };
  await native.invoke("start", {events});
  session = "desktop";
  const beat = setInterval(() => native.invoke("control", {line:"heartbeat"}).catch(() => clearInterval(beat)), 1000);
  try {
    const result = await ended;
    if (result.error) throw Error(result.error);
  } finally {
    clearInterval(beat);
  }
}

function lobby(show) {
  document.body.classList.toggle("idle", show);
  $("#lobby").hidden = !show;
  $("#hostRoom").disabled = false;
  if (show) $("#status").textContent = "Ready";
  if (!$("#routes").hidden) setTimeout(checkRoutes, 600);
}
$("#hostRoom").onclick = () => start(true);

async function start(explicit = false) {
  if (connection) return;
  $("#hostRoom").disabled = true;
  notice.hidden = true;
  connection = new AbortController();
  run.disabled = true;
  try {
    if (native) return await desktopStream();
    const response = await fetch("/stream", {
      method:"POST", headers:explicit ? {...headers,"X-RoomMic-Start":"1"} : headers,
      signal:connection.signal
    });
    if (service?.onDemand && response.status === 409) return;
    if (service?.onDemand && response.status === 503)
      throw Error(service.backend === "pipewire" ?
        "Cannot open PipeWire. Check the output and the user session on the host." :
        "Audio unavailable. Close other players using the output and try again.");
    if (response.status === 409) throw Error("Another mixer tab is open. Close it, then try again.");
    if (response.status === 403) throw Error("Open the full private link printed by the launcher.");
    if (!response.ok) throw Error("Cannot start receiver. Check the native build.");
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      buffer += value;
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        const msg = JSON.parse(line);
        receive(msg);
      }
    }
    if (!service?.onDemand && !reconnecting && !run.disabled) throw Error("Receiver disconnected. Check the terminal before restarting.");
  } catch (e) {
    if (!reconnecting && e.name !== "AbortError") {
      if (!(e instanceof Error)) e = new Error(String(e));
      notice.textContent = e.message.includes("Address already in use") ?
        "Audio port busy. Stop the terminal receiver with q and Enter, then try again." : e.message;
      notice.hidden = false;
    }
  } finally {
    if (native) document.title = "RoomMic · Stopped";
    connection.abort();
    connection = session = roomCode = null;
    pending.clear();
    ending = false;
    $("#ip").textContent = "—";
    reveal();
    render(null);
    if (qrDialog.open) qrDialog.close();
    updateQr();
    if (service?.onDemand) lobby(true);
    run.textContent = "Start receiver";
    run.disabled = reconnecting;
  }
}
run.onclick = () => {
  if (!connection) return start(true);
  run.disabled = true;
  command("q");
};
$("#panic").onclick = () => command("m");
document.addEventListener("keydown", e => { if (e.key === "Escape") command("m"); });
window.addEventListener("pagehide", () => connection?.abort());
$("#hide").onclick = () => { hidden = !hidden; reveal(); };
target.onchange = () => {
  if (target.value && target.checkValidity()) command("t " + target.value, "target");
  target.blur();
};
if (native) {
  document.addEventListener("keydown", e => {
    if (e.key === "F11") {
      e.preventDefault();
      native.invoke("fullscreen");
    }
  });
}
render(null);
discoverService().then(() => {
  if (service?.onDemand && !service.active) lobby(true);
  else start();
});
