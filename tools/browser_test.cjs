// Run from repository root with playwright-core and Chrome. All media is synthetic.
const {chromium} = require("playwright-core");
const {spawn} = require("node:child_process");
const assert = require("node:assert/strict");
const {once} = require("node:events");

async function test() {
  const server = spawn("python3", ["tools/browser_fixture.py"], {stdio:["ignore","pipe","inherit"]});
  let browser;
  try {
    const [line] = await once(server.stdout, "data");
    const link = String(line).trim();
    browser = await chromium.launch({channel:"chrome", args:[
      "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"
    ]});
    const context = await browser.newContext({ignoreHTTPSErrors:true});
    context.setDefaultTimeout(6000);
    const errors = [];
    context.on("page", page => page.on("pageerror", e => errors.push(e.message)));
    const host = await context.newPage();
    await host.goto(link);
    await host.locator("#hostRoom").click();
    await host.locator("#qrBtn").click();
    const url = await host.locator("#qrUrl").innerText();
    assert.equal(url, new URL(link).origin + "/mic#K7P-4M9");
    await host.locator("#closeQr").click();
    const phone = await context.newPage();
    await phone.setViewportSize({width:375,height:720});
    await phone.goto(url);
    await phone.evaluate(() => {
      const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      window.tracks = [];
      navigator.mediaDevices.getUserMedia = async opts => {
        const stream = await open(opts);
        window.tracks.push(...stream.getTracks());
        return stream;
      };
      const code = document.querySelector("#codeInput");
      code.onkeydown({key:"Enter"});
      code.onkeydown({key:"Enter"});
    });
    await phone.locator("#netPill.ok").waitFor();
    assert.equal(await phone.locator("#airPill").innerText(), "● MUTED");
    await phone.locator("#toggleBtn").click();
    await phone.locator("#airPill.live").waitFor();
    await phone.locator("#leaveBtn").click();
    const states = () => phone.evaluate(() => tracks.map(t => t.readyState));
    assert.deepEqual(await states(), ["ended"]);
    await phone.locator("#grabBtn").click();
    await phone.locator("#netPill.ok").waitFor();
    await host.locator("article:last-child button").click();
    await host.locator("#mode.on").waitFor();
    await host.keyboard.press("Escape");
    await host.locator("#mode:not(.on)").waitFor();
    await host.locator("#run").click();
    await host.locator("#hostRoom").waitFor();
    await phone.locator("#grabBtn").waitFor();
    assert.deepEqual(await states(), ["ended","ended"]);
    assert.deepEqual(errors, []);
    console.log("Lobby, QR link, double join, mute, leave, rejoin and end room passed");
  } finally {
    await browser?.close();
    server.kill("SIGINT");
  }
}
test().catch(error => { console.error(error); process.exitCode = 1; });
