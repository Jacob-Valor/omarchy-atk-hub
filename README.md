# omarchy-atk-hub

Make ATK gaming peripherals (keyboard + mouse + 8K dongle) fully manageable from
Linux — including `hub.atk.pro` configuration and firmware updates in Chromium
browsers.

Tested on Omarchy (Arch, kernel 7.3.6-11-omarchy) with:

| Device | USB ID | Role |
|---|---|---|
| ATK 68 RX keyboard | `373b:11c0` (boot mode: `373b:2177`, `373b:2178`) | wired hall-effect keyboard |
| ATK Mouse 8K Dongle | `373b:101b` | receiver for ATK A9 Ultra (`373b:1119` wired) |
| ATK A9 Ultra | `373b:1119` | hall-effect mouse |

Other ATK/VXE receivers (e.g. `373b:111a`, `373b:1216`) should work with the same
vendor-wide udev rule; add their PID to `policies/atk-webhid.json` so the policy
grants them too (with `--no-policy` you pick them in the chooser instead).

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
  without a prompt. Remove origins you don't use from `policies/atk-webhid.json`.

### Policy PIDs

`101b` (mouse dongle), `1119` (A9 Ultra wired), `11c0` (ATK 68 RX),
`2177`/`2178` (ATK 68 RX bootloader). Add your model's PID if you use another
ATK device — `lsusb | grep -i atk` to find it.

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
Click the bolt for a popup with one card per device (status dot, receiver and
mouse firmware, battery bar); right-click opens `hub.atk.pro`. A banner at the
top, and the bolt's urgent color, flag the one thing that needs you, most
urgent first: probe failure, missing device access (run `install.sh`), keyboard
in update mode (don't unplug), or a newer mouse firmware.

`install.sh` copies it into `~/.config/omarchy/plugins/`; by hand:

```bash
mkdir -p ~/.config/omarchy/plugins
cp -r omarchy-plugin/jacob.atk-hub ~/.config/omarchy/plugins/
```

The status probe (`atk-hub-probe`, run from the plugin directory every 15 s)
only opens hidraw nodes whose USB ID is a known ATK device, and needs the ACLs
from the udev rule. Keyboard firmware cannot be read (its protocol is
encrypted), so the widget shows "check in hub" for it rather than guessing.
The newest known mouse firmware is pinned as `LATEST_MOUSE` in the probe.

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

## License

MIT. No ATK binaries are redistributed; the policy files only name USB IDs.
