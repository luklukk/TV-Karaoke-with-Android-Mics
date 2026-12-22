# RoomMic on Linux

The desktop app is the main way to run RoomMic. The same package also has a terminal receiver, a foreground LAN server and a background service. Run only one receiver per computer.

## Build and install

[Download a build](../README.md#install) or make one on Ubuntu 24.04 amd64 with stable Rust and Cargo. Run from the repository root.

```sh
sudo apt install --no-install-recommends build-essential pkg-config libpipewire-0.3-dev libssl-dev libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev
linux/unified.sh
sudo apt install ./build/roommic_*_amd64.deb
```

The Debian package is named `roommic-lan` so that it upgrades earlier installs. The executable `build/roommic-*-linux-amd64` also works directly when the same runtime libraries are present.

| Command | Behavior |
| --- | --- |
| `roommic` | Opens the desktop app when a display is available and shows help over headless SSH |
| `roommic outputs` | Lists the speakers and which of them RoomMic and the browser use |
| `roommic lan` | Starts a foreground HTTPS mixer without a window and prints the join link |
| `roommic terminal` | Runs the interactive terminal mixer without a web server |
| `roommic service link` | Shows the join link and TLS fingerprint |
| `roommic --version` | Prints the installed version |

The desktop app runs its own LAN server on TCP 41749, so guest QR codes work without extra setup. The server stays reachable between rooms and stops when the window closes. Phones cannot keep a room open. If the boss starts a room from their phone and closes the page while the window is idle, the room ends after ten seconds.

If the optional service below is running for the same account, the window joins that room instead. Closing the window then leaves the room running. Esc mutes when the window has focus and F11 toggles fullscreen.

## Updates

Press **Updates** in the desktop window to look for a newer release. If there is one, **Get RoomMic** opens its page on GitHub, which has the install command. Reopen RoomMic afterwards. Settings and the certificate stay in place.

The button includes pre-releases, which are not signed. RoomMic contacts GitHub only when you press it. The [background service](#optional-user-service) has its own updater, which accepts only signed stable releases.

## Settings

Defaults suit most setups. To change them, create `~/.config/roommic-lan/settings.json` as the account that runs RoomMic. Include only the settings you want to change, then reopen RoomMic. Command-line flags take precedence.

```json
{
  "bind": "",
  "sink": "",
  "quantum": 128,
  "target": 12,
  "master": 25
}
```

| Setting | Meaning |
| --- | --- |
| `bind` | Private IPv4 address to use. Empty follows the default network route, which moves from Wi-Fi to Ethernet on its own. |
| `sink` | PipeWire name of a fixed output, shown by `roommic outputs`. Empty follows the desktop's default output. |
| `quantum` | Requested PipeWire frames per callback. Choose 64, 96, 128, 256 or 512. |
| `target` | Initial microphone queue in ms, 2–80. |
| `master` | Initial vocal mix volume in percent, 1–100. Rooms always start muted. |

The queue adapts by default. Each singer can gain up to 8 ms after dropouts, and the reserve shrinks as playback stabilizes. Turn it off under **Jitter buffer** for fixed tests.

## Silent speakers

**Only Dummy Output** means the account running RoomMic cannot reach the sound card. On a desktop PC the card belongs to whoever is signed in at the screen. Compare the two accounts with `loginctl list-sessions`, then open RoomMic from the one on `seat0`. `roommic outputs` should list the real speakers.

If the speakers are listed but silent, check that RoomMic and the browser show under the same output, that Master is unmuted, and that the system volume is up. Select the analog output in the sound settings when an amplifier is on the headphone jack.

## Reinstall after a wipe

Keep three things on a drive that survives: the `.deb`, the settings file and the saved identity. The identity keeps the certificate the same, so phones that accepted it are not warned again if the IP address is unchanged. It contains a private key, so store the backup where only you can read it.

Back up as the account that runs RoomMic. The files appear after the first run. Leave out `settings.json` if you never made one.

```sh
umask 077
tar -C ~ -czf roommic-backup.tgz .config/roommic-lan/settings.json .local/state/roommic-lan/{server.pem,server.key}
```

After the wipe, install the package from an administrator account. Then restore as the signed-in account before opening RoomMic.

```sh
sudo apt install ./roommic_*_amd64.deb
tar -C ~ -xzf roommic-backup.tgz
mkdir -p ~/.config/autostart && cp /usr/share/applications/roommic.desktop ~/.config/autostart/
```

## Move from the Docker receiver

The Docker receiver was removed in 0.8.0. Stop and remove the old container first, because it uses the same UDP ports. Its files use the same formats. To keep the settings and certificate, copy `config/roommic.json` to `~/.config/roommic-lan/settings.json`, and `server.pem` and `server.key` from `data` to `~/.local/state/roommic-lan/`. Make the signed-in account their owner and keep them private with `chmod 600`. Clear `bind` if the address has changed. The mixer port is now 41749, so replace old bookmarks.

## Optional user service

Run as the PipeWire user after installing the Debian package. The desktop app does not need this service. It suits a receiver that should run without a window. For boot without login, enable lingering only if desired. Check that the user has access to a physical audio sink after reboot. Lingering cannot provide device permissions or a graphical desktop for Chromium.

```sh
sudo loginctl enable-linger "$USER"
roommic-service enable --auto-update
roommic-service link
wpctl status
```

Omit `--auto-update` to leave scheduled checks off on a fresh install. Keep the link and files in `~/.local/state/roommic-lan/` private. The service reads the same [settings](#settings). Extra flags can go in `~/.config/roommic-lan/environment` as `ROOMMIC_OPTIONS="--no-mdns"`. Restart the service after a change. Verify the fingerprint again after an address change.

| Command as the normal user | Action |
| --- | --- |
| `roommic-service link` | Print the current join link and certificate fingerprint |
| `roommic-service status` | Show selected version, service state and update timer |
| `roommic-service rotate` | Restart with a new room code, a new boss and the room muted |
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

The terminal receiver starts muted. Use `u` and `m` for master, `v 25` for master percent, `c 1 75` for channel gain, `c 1 m` or `c 1 u` for channel mute, `e 1 2 100` for mic 1 with effect 2 (Monster) at 100% (`h` lists the effects), `t 12` for queue target in ms, `s` for status and `q` to quit. For a local developer panel run `python3 linux/web.py` instead of the terminal receiver.
