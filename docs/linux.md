# Linux without Docker

Use this guide for the native desktop window, terminal or systemd service. For on-demand rooms and shared playback see [Docker](../linux/docker/README.md). Run only one receiver per address. Stop any other RoomMic service before switching.

## Build and install

The unified target is Ubuntu 24.04 amd64. Install stable Rust and Cargo on the build machine. Run from the repository root.

```sh
sudo apt install --no-install-recommends build-essential pkg-config libpipewire-0.3-dev libssl-dev libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev
linux/unified.sh
apt -s install --no-install-recommends ./build/roommic_0.7.2_amd64.deb
sudo apt install --no-install-recommends ./build/roommic_0.7.2_amd64.deb
systemctl --user daemon-reload
```

Review the simulated upgrade first. The installer keeps the `roommic-lan` package identity for migration and includes the service units. The executable `build/roommic-0.7.2-linux-amd64` works directly with the required GTK, WebKitGTK, PipeWire, OpenSSL and Python 3.12 runtimes. Use it in place of `roommic` for foreground commands. [Releases](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases) and CI builds may represent different revisions.

| Command | Behavior |
| --- | --- |
| `roommic` | Opens the desktop mixer when a display is available and shows help over headless SSH |
| `roommic gui` | Opens Tauri and joins the current user's running unified LAN room, or starts a local-only room |
| `roommic lan` or `roommic cli` | Starts a foreground HTTPS mixer and prints its private link |
| `roommic terminal` | Runs the native interactive terminal mixer without a web server |
| `roommic service status` | Checks the installed background receiver and timer |
| `roommic service link` | Shows the private service link and TLS fingerprint |
| `roommic --version` | Prints the installed executable version |

Start LAN mode first if you want the window and browser to control the same native room. The desktop attaches over a per-user Unix socket. It cannot attach to the Docker container. Closing an attached window leaves the service running. Closing a standalone window ends its local room. Esc mutes when focused and F11 toggles fullscreen.

A foreground `roommic lan` process requires an open terminal. Open its full private HTTPS link and verify the fingerprint before accepting the certificate. The launcher generates a new identity each time. Use the installed service for persistent identity. Android works with every Linux receiver. Browser mics need an HTTPS LAN server. No guest QR appears in standalone desktop or localhost mode.

## Optional user service

Run as the PipeWire user after installing the Debian package. For boot without login, enable lingering only if desired. Check that the user has access to a physical audio sink after reboot. Lingering cannot provide device permissions or a graphical desktop for Chromium.

```sh
sudo loginctl enable-linger "$USER"
roommic-service enable --auto-update
roommic-service link
wpctl status
```

Omit `--auto-update` to leave scheduled checks off on a fresh install. Keep the link and files in `~/.local/state/roommic-lan/` private. For several network interfaces, put `ROOMMIC_OPTIONS="--bind 192.168.1.25"` in `~/.config/roommic-lan/environment` with your own address and restart the service. Verify the fingerprint again after an address change.

| Command as the normal user | Action |
| --- | --- |
| `roommic-service link` | Print the current private URL and certificate fingerprint |
| `roommic-service status` | Show selected version, service state and update timer |
| `roommic-service rotate` | Revoke the private link and restart the room muted |
| `roommic-service update` | Check now and install an eligible update while idle |
| `roommic-service auto-on` / `roommic-service auto-off` | Enable or disable scheduled checks |
| `roommic-service rollback` | Return to the retained previous version when idle and turn off scheduled updates |
| `systemctl --user stop roommic-lan` | Stop until manually started or the next boot |
| `roommic-service disable` | Stop and disable both service and timer |
| `journalctl --user -u roommic-lan -u roommic-update -n 50 --no-pager` | Read recent service and update logs |

**Service** in the browser checks the installed channel and can restart the managed receiver after confirmation. This disconnects everyone. Rejoin with the new code. To update the runtime, stop phone senders, close host windows and wait at least a minute.

The [systemd timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html) checks daily around 04:00–04:30 NUC local time, with catch-up after missed runs. The receiver works offline. Only the optional update check needs GitHub access. Close mixer tabs and stop phone senders for at least a minute to allow an update. If busy or offline the service keeps running and the timer tries again the following day.

The updater selects newer stable `roommic-vX.Y.Z` releases from the [repository releases](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases) containing both the matching amd64 executable and detached signature. It skips prereleases and other products. [OpenSSL](https://docs.openssl.org/3.0/man1/openssl-pkeyutl/) verifies the executable using the pinned Ed25519 public key before staging it. The embedded version must match the release. It switches the user's active service runtime, restarts the receiver and reverts on failed startup. This checks process readiness, not physical playback. The desktop shortcut, foreground commands, management command, systemd units, trust key and OS libraries stay at the installed Debian package version. Those require an explicit package upgrade. A successful update starts a new muted room and changes the phone code.

## Headless and development builds

For a small native installation without the desktop dependencies, `linux/package-lan.sh` produces a separate LAN-only package and archive. This uses the `lan-v` signed update channel. Install one Debian variant at a time. Both use the same service name. Use the unified package to switch to the desktop channel.

```sh
sudo apt install g++ pkg-config libpipewire-0.3-dev libssl-dev
linux/build.sh
.tools/roommic-linux --quantum 128 --target 12 --master 25
```

The terminal receiver starts muted. Use `u` and `m` for master, `v 25` for master percent, `c 1 75` for channel gain, `c 1 m` or `c 1 u` for channel mute, `t 12` for queue target in ms, `s` for status and `q` to quit. For a local developer panel run `python3 linux/web.py` instead of the terminal receiver.
