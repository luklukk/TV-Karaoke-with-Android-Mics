"use strict";
const $ = selector => document.querySelector(selector);
const native = window.__TAURI__?.core;
// On the LAN the boss's phone saved a token when it joined with the room code.
// Only the loopback developer panel takes a key from its link.
const lan = !native && location.protocol === "https:";
const key = native ? null : lan ? localStorage.roommicToken : location.hash.slice(1) || sessionStorage.roommic;
if (key && !lan) sessionStorage.roommic = key;
const invite = location.hash;
if (!native) history.replaceState(null, "", "/");
const headers = {"X-RoomMic": key || ""};
let session, connection, roomCode, micUrl, hidden = false, shared = false, onDemand = false;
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
let service, reconnecting = false, routeNotice = "";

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
  onDemand = info.onDemand;
  showRoutes();
  serviceButton.hidden = false;
  serviceButton.textContent = info.managed ? "Service" : "Updates";
  $("#serviceKind").textContent = info.managed ? "RoomMic service" : "Foreground receiver";
  $("#version").textContent = (info.channel === "lan-v" ? "LAN " : "RoomMic ") + info.version;
  restart.hidden = !info.managed;
  restart.disabled = false;
  checkUpdate.disabled = false;
}

function showRoutes() {
  if (!$("#routes").hidden) return;
  $("#routes").hidden = false;
  checkRoutes();
}

async function checkRoutes() {
  const button = $("#checkRoutes"), status = $("#routeStatus"), list = $("#routeList");
  if ((!native && !service) || button.disabled || $("#routes").hidden) return;
  button.disabled = true;
  list.replaceChildren();
  status.textContent = "Checking host playback links…";
  try {
    const data = native ? await native.invoke("outputs") :
      await serviceRequest("audio", {"X-RoomMic-Instance": service.instance});
    status.textContent = data.message;
    const silent = !data.outputs.some(s => !s.dummy) ||
      data.outputs.some(s => s.dummy && s.clients.length);
    status.classList.toggle("warn", silent);
    // This panel sits below the mixer. Nobody can hear a dummy output, so say it at the top.
    if (silent) {
      notice.textContent = routeNotice = data.message;
      notice.hidden = false;
    } else if (routeNotice && notice.textContent === routeNotice) {
      notice.hidden = true;
    }
    for (const sink of data.outputs) {
      const item = document.createElement("div");
      item.textContent = sink.label + " · " + (sink.clients.join(" + ") || "No active streams");
      list.append(item);
    }
  } catch {
    status.textContent = "Output check unavailable. Retry or check PipeWire on the receiver.";
  } finally {
    button.disabled = false;
  }
}
$("#checkRoutes").onclick = checkRoutes;

serviceButton.onclick = () => {
  servicePanel.hidden = !servicePanel.hidden;
  serviceButton.setAttribute("aria-expanded", String(!servicePanel.hidden));
  if (native && !servicePanel.hidden) checkDesktop();
};

// The desktop app finds the newest release and opens its page in the browser.
async function checkDesktop() {
  const result = $("#checkResult"), release = $("#release");
  if (checkUpdate.disabled) return;
  checkUpdate.disabled = true;
  release.hidden = true;
  result.textContent = "Checking GitHub for a newer release…";
  let version, found;
  try {
    ({version, found} = await native.invoke("newest"));
    $("#version").textContent = "RoomMic " + version;
  } catch { /* Shown below as a failed check. */ }
  const latest = found?.latest;
  result.textContent = !found ? "Could not reach GitHub. Check the internet connection and try again." :
    found.available ? "Version " + latest + " is available. Install it from its release page, then reopen RoomMic." :
    "You have the newest version.";
  release.textContent = found?.available ? "Get RoomMic " + latest + " ↗" :
    latest ? "View RoomMic " + latest + " on GitHub ↗" : "View releases on GitHub ↗";
  release.classList.toggle("update", Boolean(found?.available));
  release.onclick = e => {
    e.preventDefault();
    native.invoke("release", {version:latest || null}).catch(error => {
      result.textContent = String(error);
    });
  };
  release.hidden = checkUpdate.disabled = false;
}

checkUpdate.onclick = async () => {
  if (native) return checkDesktop();
  const current = service;
  const result = $("#checkResult");
  const release = $("#release");
  checkUpdate.disabled = true;
  release.hidden = true;
  result.textContent = current.managed ? "Checking GitHub for stable releases…" : "Checking GitHub for a newer release…";
  try {
    const data = await serviceRequest("check", {"X-RoomMic-Instance": current.instance});
    if (current !== service) return;
    if (data.available) {
      result.textContent = "Version " + data.latest + " is available. " +
        (current.managed ? "For automatic updates, stop phone senders and close all mixers before the scheduled check." : "");
      release.href = "https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases/tag/" + current.channel + data.latest;
      release.hidden = false;
    } else {
      result.textContent = !data.latest ? "No eligible releases found." :
        current.managed ? "Up to date. No newer stable release found." : "Up to date. No newer release found.";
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
      // Reload the new service's bundled UI. localStorage retains the boss token.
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
  if (!lan) return;
  try {
    const info = await serviceRequest("status");
    showService(info);
    if (info.restarting) return reconnect(info.instance);
    if (sessionStorage.roommicRestart === info.instance) {
      recovery.hidden = false;
      recovery.textContent = info.onDemand ? "Service restarted. Start a new room when ready." : "Service restarted. Singers need the new room code.";
    }
    sessionStorage.removeItem("roommicRestart");
  } catch (e) {
    // Everyone else joins as a singer. The mic page shows its own mixer tab.
    if (e.message !== "403" || window.parent !== window) return;
    location.replace("/mic" + invite);
    return true;
  }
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
  const effect = el.querySelector("select");
  const amount = el.querySelector(".effect input");
  effect.setAttribute("aria-label", name + " vocal effect");
  amount.setAttribute("aria-label", name + " effect amount");
  el.querySelector(".effect").classList.toggle("none", master);
  let effectHold = 0;
  effect.onchange = amount.oninput = () => {
    effectHold = performance.now() + 350;
    amount.disabled = effect.value === "0";
    command("e " + (i+1) + " " + effect.value + " " + amount.value, name + " effect");
  };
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
    if (!master && performance.now() >= effectHold) {
      effect.disabled = !active;
      if (document.activeElement !== effect || !active) effect.value = c?.effect || 0;
      amount.value = c?.amount ?? 100;
      amount.disabled = !active || !c.effect;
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
const adaptive = $("#adaptive");
adaptive.onchange = () => command("j " + Number(adaptive.checked), "adaptive");

function render(d) {
  $("#jitter").hidden = !d;
  adaptive.checked = Boolean(d?.adaptive);
  const count = d?.channels.filter(c => c.active).length || 0;
  $("#count").textContent = count + " / 4 connected";
  $("#mode").textContent = d?.live ? "Master live" : "Master muted";
  $("#mode").classList.toggle("on", Boolean(d?.live));
  $("#status").textContent = d ? (shared ? "Shared LAN room" : "Receiver running") : "Offline";
  $("#status").classList.toggle("on", Boolean(d));
  $("#output").textContent = d ? "PipeWire · " + d.state : "—";
  $("#panic").disabled = target.disabled = !d;
  if (document.activeElement !== target) target.value = d?.target || "";
  for (let i=0; i<4; i++) strips[i](d?.channels[i], d);
  strips[4](d && {active:true, peak:d.output, gain:d.master, muted:!d.live}, d);
  const delay = d?.delay_us >= 0 ? (d.delay_us/1000).toFixed(2) + " ms" : "unknown";
  $("#audio").textContent = d ? $("#audio").dataset.request + " · " + d.burst +
    " frames actual · " + (d.gap_us/1000).toFixed(2) + " ms callback gap · " +
    delay + " PipeWire delay" + " · " + d.bad + " rejected packets" : "";
}
const qrBtn = $("#qrBtn");
const qrDialog = $("#qrDialog");
const qrCanvas = $("#qrCanvas");
const qrCodeLabel = $("#qrCodeLabel");
const qrUrl = $("#qrUrl");

function updateQr() {
  if (!roomCode || !micUrl) {
    qrCanvas.replaceChildren();
    qrCodeLabel.textContent = qrUrl.textContent = "";
    qrBtn.hidden = true;
    return;
  }
  const url = `${micUrl}#${encodeURIComponent(roomCode)}`;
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

// Inside the boss's mic page, keep that page on the current room code.
function tellPage() {
  if (lan && window.parent !== window) window.parent.postMessage({code:roomCode}, location.origin);
}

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
    if (native) {
      onDemand = Boolean(msg.onDemand);
      $("#qrFingerprint").textContent = msg.fingerprint || "";
      $("#qrCheck").hidden = !msg.fingerprint;
      showRoutes();
    }
    micUrl = msg.mic || (location.protocol === "https:" ? location.origin + "/mic" : null);
    roomCode = msg.code;
    tellPage();
    lobby(false);
    reveal();
    updateQr();
    $("#ip").textContent = msg.ip;
    $("#audio").dataset.request = msg.quantum + " frames requested";
  }
  if (msg.channels) {
    render(msg);
    run.disabled = false;
    const stopLabel = onDemand ? "End room" : shared ? "Stop for everyone" : "Stop receiver";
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
    if (onDemand && response.status === 409) return;
    if (onDemand && response.status === 503)
      throw Error("Cannot open PipeWire. Check the output on the receiver.");
    if (response.status === 409) throw Error("Another mixer tab is open. Close it, then try again.");
    if (response.status === 403) throw Error(lan ? "Only the boss has the mixer. Join with the room code first." : "Open the full private link printed by the launcher.");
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
    if (!onDemand && !reconnecting && !run.disabled) throw Error("Receiver disconnected. Check the terminal before restarting.");
  } catch (e) {
    if (!reconnecting && e.name !== "AbortError") {
      if (!(e instanceof Error)) e = new Error(String(e));
      notice.textContent = e.message.includes("Address already in use") ?
        "Another RoomMic receiver is already running on this computer. Close it, then try again." : e.message;
      notice.hidden = false;
    }
  } finally {
    if (native) document.title = "RoomMic · Stopped";
    connection.abort();
    connection = session = roomCode = null;
    tellPage();
    pending.clear();
    ending = false;
    $("#ip").textContent = "—";
    reveal();
    render(null);
    if (qrDialog.open) qrDialog.close();
    updateQr();
    if (onDemand || native) lobby(true);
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
  // The webview has no tabs. Open KaraFun in the desktop's own browser.
  $("#karafun").textContent = "Open KaraFun ↗";
  $("#serviceKind").textContent = "Desktop app";
  $("#version").textContent = "RoomMic";
  $("#release").href = "https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases";
  serviceButton.textContent = "Updates";
  serviceButton.hidden = false;
  $("#karafun").onclick = e => {
    e.preventDefault();
    native.invoke("karafun").catch(error => {
      notice.textContent = String(error);
      notice.hidden = false;
    });
  };
  document.addEventListener("keydown", e => {
    if (e.key === "F11") {
      e.preventDefault();
      native.invoke("fullscreen");
    }
  });
}
render(null);
discoverService().then(leaving => {
  if (leaving) return;
  if (service?.onDemand && !service.active) lobby(true);
  else start();
});
