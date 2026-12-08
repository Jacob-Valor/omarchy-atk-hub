# omarchy-atk-hub

Make ATK gaming peripherals (keyboards, mice, wireless receivers, headsets)
fully manageable from Linux — including `hub.atk.pro` configuration and
firmware updates in Chromium browsers.

Every device ATK's own hub supports is covered: 381 devices from hub 3.2.35
(ATK plus partner brands the hub serves, such as VXE, VGN and YOGO), with their
bootloader IDs. See [Supported devices](#supported-devices).

Tested on Omarchy (Arch, kernel 7.3.6-11-omarchy) with:

| Device | USB ID | Role |
|---|---|---|
| ATK 68 RX keyboard | `373b:11c0` (boot mode: `373b:2177`, `373b:2178`) | wired hall-effect keyboard |
| ATK Mouse 8K Dongle | `373b:101b` | receiver for ATK A9 Ultra (`373b:1119` wired) |
| ATK A9 Ultra | `373b:1119` | hall-effect mouse |

Other models are covered by the same files but untested; reports welcome.

## Why it is needed

1. `/dev/hidraw*` is `root:root 0600` by default, so Chromium's WebHID cannot
   open the vendor interfaces — the hub shows "Sleep" or nothing at all.
2. Even with readable nodes, Chromium asks for a per-origin WebHID grant via its
   native picker, and re-prompts **mid-update** when the keyboard re-enumerates
   into its bootloader PID — which is exactly what stalls firmware updates
   ("Update interrupted" / step 2 "Connect upgrade device").

The fix is two policy files plus one udev rule. No daemon, no script running in
the background, no drivers installed.

## Install

```bash
git clone https://github.com/Jacob-Valor/omarchy-atk-hub.git
cd omarchy-atk-hub
./install.sh          # asks for your sudo password for the /etc files
```

`sudo ./install.sh` works too; the Omarchy plugin is still installed as (and
owned by) the user who invoked sudo.

Then restart your browser once (policies are read at startup) and open
<https://hub.atk.pro/>; devices appear with no chooser prompts.

```text
usage: install.sh [--no-policy] [--uninstall]
```

`--no-policy` installs only the udev rule; you then click "Add Device" in the hub
and pick each device once per browser profile.

## What it installs

| File | Purpose |
|---|---|
| `/etc/udev/rules.d/71-atk-hidraw.rules` | `MODE=0660` + `TAG+=uaccess` for every `373b` hidraw node, so the logged-in seat user can open them. The `71-` prefix is deliberate: `uaccess` ACLs are applied by `73-seat-late.rules`, so a `99-` rule sets the tag too late and grants nothing. |
| `<browser>/policies/managed/atk-webhid.json` | `WebHidAllowDevicesForUrls`: whitelists the known ATK PIDs for ATK's hub origins only. Includes bootloader PIDs so a firmware update never stalls waiting for a second grant. Installed only for browsers found on `PATH`: Chrome (`/etc/opt/chrome`), Chromium (`/etc/chromium`), Brave (`/etc/brave`), Edge (`/etc/opt/edge`). |
| `~/.config/omarchy/plugins/jacob.atk-hub/` | The Omarchy bar widget, only if `~/.config/omarchy` exists. |

### Other browsers

For a Chromium-based browser the installer doesn't know, copy
`policies/atk-webhid.json` into that browser's `policies/managed/` directory
and restart it.

### Security notes

- The udev rule covers every interface of every `373b` device, including the
  keyboard's normal typing interface, so any program you run can read its raw
  reports. This is the same trade-off as the usual VIA/QMK rules.
- The policy lets the listed hub origins open (and flash) the listed devices
  without a prompt. To drop origins you don't use, edit `HUB_ORIGINS` in
  `tools/sync-devices.py` and run `uv run tools/sync-devices.py --render`.

### Supported devices

The device list is `omarchy-plugin/jacob.atk-hub/devices.json`, generated from
the WebHID filter table inside hub.atk.pro's own JavaScript:

| Kind | Devices |
|---|---|
| keyboards | 156 |
| mice | 151 |
| wireless receivers | 55 |
| headsets | 13 |
| Keylinker | 4 |
| other | 2 |

The policy lists all of them plus 122 bootloader IDs (503 IDs in total), so
firmware updates never stop at a second chooser prompt.

- **Vendor `373b`** is ATK's own; the udev rule covers every device under it,
  including models newer than this list.
- **Shared vendors** (`3554` CompX, `1a81` Holtek, `0c45` Sonix, `320f`,
  `413d`, `0666`, `1fc9` NXP) are also used by other brands, so the rule only
  names the exact ATK products under them.
- The hub's monitor/tablet/glasses/speaker/webcam/dock/microphone entries use
  round placeholder IDs with no hardware evidence and are left out.

Refresh the list when ATK ships new models:

```bash
uv run tools/sync-devices.py    # fetches hub.atk.pro, rewrites devices.json, policy, rule
```

### Chromium notice

Chrome/Chromium will show a *"Your browser is managed by your organization"*
notice. That is normal for policy files; remove the policy files if you dislike
it.

## Uninstall

```bash
./install.sh --uninstall
```

removes the udev rule, every policy file listed above, and the Omarchy plugin,
then reloads udev.

## Verification

```bash
tools/verify.sh
```

checks the rule, the `uaccess` tag and your ACL on every ATK hidraw node, and
the policy file of each installed browser. Exit status is non-zero on failure.

In the browser (needs the policy + a browser restart), on hub.atk.pro open the
DevTools console and run:

```js
(await navigator.hid.getDevices()).map(d => d.productName)
```

Firmware rows in the hub: keyboard and mouse, **Other settings** → firmware
version / latest version.

## Omarchy shell plugin

`omarchy-plugin/jacob.atk-hub/` is an [Omarchy](https://omarchy.org) bar widget.
Click the bolt for a popup with one card per connected ATK device: its model
name and kind, a status dot, and for CompX wireless receivers the receiver
firmware, the mouse's firmware and a battery bar. Right-click opens
`hub.atk.pro`. A banner at the top, and the bolt's urgent color, flag the one
thing that needs you, most urgent first: probe failure, missing device access
(run `install.sh`), a device in update mode (don't unplug), or a newer mouse
firmware.

`install.sh` copies it into `~/.config/omarchy/plugins/`; by hand:

```bash
mkdir -p ~/.config/omarchy/plugins
cp -r omarchy-plugin/jacob.atk-hub ~/.config/omarchy/plugins/
```

The status probe (`atk-hub-probe`, run from the plugin directory every 15 s)
recognises devices from `devices.json`, and needs the ACLs from the udev rule.
It only opens hidraw nodes of ATK devices and only sends commands to CompX
receivers; other devices show name and state. Keyboard firmware cannot be read
(its protocol is encrypted), so keyboard cards show no version rather than a
guess; check it in the hub. Newest known mouse firmware per receiver is pinned in
`LATEST_MOUSE_FW` in the probe; without an entry, no update is claimed.

## Updating firmware

1. Open <https://hub.atk.pro/> (Chromium-based browser).
2. Keep the mouse awake (move it) while the page loads; the dongle reports the
   mouse offline while it sleeps, and the hub then hides the device.
3. Device card → **Other settings** → firmware row → update.
4. The keyboard re-enumerates as `ATK68 RX Upgrade` (`373b:2177`) during the
   flash; the policy whitelist covers it, so the update cannot stall at
   step 2 "Connect upgrade device".

Firmware updates are always at your own risk — do not unplug during the flash.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Hub shows keyboard as "Sleep" | hidraw ACL missing — re-run `sudo ./install.sh` and re-check `getfacl`. |
| Mouse card missing | Mouse asleep — move/click it, then reload the page. |
| "Failed to open the device" in `chrome://device-log` | udev rule not reloaded — `sudo udevadm control --reload-rules && sudo udevadm trigger --action=change --subsystem-match=hidraw`. |
| Device not granted | Your PID is not in the policy — add it, restart the browser. |
| Wrong language in the hub | Settings icon (top right) → English. |

## Related work

- [atk-hub-linux](https://github.com/GuilhermeDosSantosSantana/atk-hub-linux) —
  chooser-only bridge for `373b:1216` (no bootloader PIDs, no policy).
- [CachyOS thread](https://www.reddit.com/r/cachyos/comments/1vzpu7w/) —
  manual `setfacl` workaround (session-only; lost on replug).
- [hrtz PROTOCOL.md](https://github.com/azaek/hrtz/blob/main/docs/PROTOCOL.md) —
  CompX mouse protocol reference used to read the dongle's firmware version.

## Development

Python tooling is managed with [uv](https://docs.astral.sh/uv/); users never
need it, because the probe uses only the standard library and runs on the
system `python3` (3.11+).

```bash
uv sync                                         # ruff, pinned in uv.lock
uv run python -m unittest discover -s tests     # probe tests, no hardware needed
uv run ruff check && uv run ruff format --check
shellcheck -x install.sh tools/verify.sh
```

CI runs the same on Python 3.11 and 3.14.

### Panel preview

`tools/preview/render.py` renders the panel without Omarchy, using Omarchy's
real shell code (`qs.Commons`, `qs.Ui`: colors, spacing, buttons, header) from
a fresh clone of its repo, the system's current Omarchy theme (Omarchy's default
palette where there is none), and the real probe on fake hardware. Only the
Quickshell runtime and the Wayland popup window are stand-ins.

```bash
uv run --group preview tools/preview/render.py           # PNGs in preview-out/
uv run --group preview tools/preview/render.py --check   # fail on any QML warning
```

`--check` fails on any QML warning or on a wrong banner/device count in any of
six states (update, asleep, no access, update mode, empty, probe crash). CI runs
it on every push and weekly, so a change in Omarchy's shell API shows up there.

## License

MIT. No ATK binaries are redistributed; the policy files only name USB IDs.
