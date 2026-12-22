"use strict";
// The first guest to join is the boss. Their page gets a second tab with the mixer.
// Both tabs live in one page because phones stop the mic when its page is hidden.
window.RoomMicBoss = (() => {
  const tabs = document.querySelector("#tabs");
  const micTab = document.querySelector("#micTab");
  const mixerTab = document.querySelector("#mixerTab");
  const stage = document.querySelector(".stage");
  let frame = null, connected = false;

  function show(mixer) {
    if (frame) frame.hidden = !mixer;
    stage.hidden = mixer;
    micTab.setAttribute("aria-pressed", String(!mixer));
    mixerTab.setAttribute("aria-pressed", String(mixer));
  }
  micTab.onclick = () => show(false);
  mixerTab.onclick = () => show(true);

  // Load the mixer at once. Its connection also keeps the role while the page is open.
  function load() {
    connected = false;
    frame?.remove();
    frame = document.createElement("iframe");
    frame.id = "mixerFrame";
    frame.title = "Mixer";
    frame.src = "/";
    document.body.append(frame);
    show(mixerTab.getAttribute("aria-pressed") === "true");
  }

  function set(boss) {
    tabs.hidden = !boss;
    document.body.classList.toggle("boss", boss);
    if (boss) {
      if (!connected) load();
    } else {
      frame?.remove();
      frame = null;
      show(false);
    }
  }

  async function post(path, body, headers) {
    try {
      return await fetch(path, {
        method: "POST", cache: "no-store", body, headers,
        signal: AbortSignal.timeout(5000),
      });
    } catch {
      throw new Error("No reply from the receiver. Check Wi-Fi and try again.");
    }
  }

  async function join(code) {
    const response = await post("/join", JSON.stringify({ code, token: localStorage.roommicToken }));
    if (!response.ok) {
      throw new Error({
        403: "Wrong room code",
        409: "No room is open. Start one on the receiver.",
        429: "Too many wrong codes. Wait a minute.",
      }[response.status] || "Could not join the room.");
    }
    const guest = await response.json();
    localStorage.roommicToken = guest.token;
    history.replaceState(null, "", "/mic#" + encodeURIComponent(code));
    set(guest.boss);
    return guest.token;
  }

  // A reloaded page gets its mixer back without joining again.
  async function restore() {
    if (!localStorage.roommicToken) return;
    try {
      const response = await post("/service/status", "", { "X-RoomMic": localStorage.roommicToken });
      if (response.ok) set(true);
    } catch { /* Joining reports connection problems. */ }
  }

  window.addEventListener("message", (event) => {
    if (event.origin !== location.origin || !frame || event.source !== frame.contentWindow) return;
    connected = Boolean(event.data.code);
    // The boss can end the room and open another, which has a new code.
    if (connected) {
      document.querySelector("#codeInput").value = event.data.code;
      history.replaceState(null, "", "/mic#" + encodeURIComponent(event.data.code));
    }
  });
  // Scanning a new QR code can reuse this page.
  window.addEventListener("hashchange", () => {
    document.querySelector("#codeInput").value = decodeURIComponent(location.hash.slice(1));
  });
  // Phones drop the connection while asleep.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && frame && !connected) load();
  });
  restore();
  return { join, set };
})();
