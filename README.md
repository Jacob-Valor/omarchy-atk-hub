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

On Omarchy, one command adds the bar widget:

```bash
omarchy plugin add https://github.com/Jacob-Valor/omarchy-atk-hub-plugin.git --enable
```

then click the bolt and **Set up access**: it opens a terminal that installs the
udev rule and browser policy below and asks for your sudo password once. Same
thing by hand: `~/.config/omarchy/plugins/jacob.atk-hub/setup/atk-hub-setup`
(takes `--no-policy`, `--with-shared-ids` and `--uninstall`, as below). Update
with `omarchy plugin update jacob.atk-hub`. The plugin repo is published from
this one's `omarchy-plugin/jacob.atk-hub/` on every change.

Anywhere else (or to install from a checkout):

```bash
git clone https://github.com/Jacob-Valor/omarchy-atk-hub.git
cd omarchy-atk-hub
./install.sh          # asks for your sudo password for the /etc files
```

`sudo ./install.sh` works too; the Omarchy plugin is still installed as (and
owned by) the user who invoked sudo. A plugin added with `omarchy plugin add`
is left alone: Omarchy updates it.

Then restart your browser once (policies are read at startup) and open
<https://hub.atk.pro/>; devices appear with no chooser prompts.

```text
usage: install.sh [--no-policy] [--with-shared-ids] [--uninstall]
```

`--no-policy` installs only the udev rule; you then click "Add Device" in the hub
and pick each device once per browser profile.

`--with-shared-ids` also grants two IDs that other hardware can carry too:
`1fc9:0021` (NXP's generic USB bootloader: firmware updates of the ATK Duckbill
ELITE and its 8k dongle-U) and `0c45:7040` (a Sonix ID: the ATK A87 PRO, and A87
PRO/Ultra firmware updates). Only owners of those models need it; rerunning
without it takes them away again.

## What it installs

| File | Purpose |
|---|---|
| `/etc/udev/rules.d/71-atk-hidraw.rules` | `MODE=0660` + `TAG+=uaccess` for every `373b` hidraw node, so the logged-in seat user can open them. The `71-` prefix is deliberate: `uaccess` ACLs are applied by `73-seat-late.rules`, so a `99-` rule sets the tag too late and grants nothing. |
| `<browser>/policies/managed/atk-webhid.json` | `WebHidAllowDevicesForUrls`: whitelists the known ATK PIDs for ATK's hub origins only. Includes bootloader PIDs so a firmware update never stalls waiting for a second grant. Installed only for browsers found on `PATH`: Chrome (`/etc/opt/chrome`), Chromium (`/etc/chromium`), Brave (`/etc/brave`), Edge (`/etc/opt/edge`). |
| `~/.config/omarchy/plugins/jacob.atk-hub/` | The Omarchy bar widget, only if `~/.config/omarchy` exists. |

### Other browsers

For a Chromium-based browser the installer doesn't know, copy
`omarchy-plugin/jacob.atk-hub/setup/policies/atk-webhid.json` into that
browser's `policies/managed/` directory and restart it.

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
| keyboards | 157 |
| mice | 151 |
| wireless receivers | 55 |
| headsets | 13 |
| Keylinker | 4 |

The policy lists all of them plus their bootloader IDs (501 IDs; 503 with
`--with-shared-ids`), so firmware updates never stop at a second chooser prompt.
A bootloader ID shared by several models (e.g. RS8 Neo and RS 63 Air) shows as
all of them in the panel.

- **Vendor `373b`** is ATK's own; the udev rule covers every device under it,
  including models newer than this list.
- **Shared vendors** (`3554` CompX, `1a81` Holtek, `320f`, `413d`, `0666`) are
  also used by other brands, so the rule only names the exact ATK products
  under them. The two IDs other hardware can carry exactly (`1fc9:0021`,
  `0c45:7040`) are opt-in, see `--with-shared-ids` above.
- The hub's monitor/tablet/glasses/speaker/webcam/dock/microphone entries use
  round placeholder IDs with no hardware evidence and are left out.

Refresh the list when ATK ships new models:

```bash
uv run tools/sync-devices.py    # fetches hub.atk.pro, rewrites devices.json, policies, rules
```

It refuses to write a list that looks broken, which is what a change in the
hub's code would produce: one missing a hardware-verified device (`101b`,
`1119`, `11c0`), with fewer than 300 devices, or more than 10% shorter than the
current one. `--force` writes it anyway.

A weekly GitHub Actions job (`sync-devices.yml`) does this and opens a pull
request when ATK added or changed devices; a new hub version with the same
devices opens none.

### Chromium notice

Chrome/Chromium will show a *"Your browser is managed by your organization"*
notice. That is normal for policy files; remove the policy files if you dislike
it.

## Uninstall

```bash
./install.sh --uninstall
```

removes the udev rules (including the opt-in one), every policy file listed
above, and the Omarchy plugin, then reloads udev.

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
name and kind, a status dot, keyboard firmware (VIA keyboards such as the ATK68
RX), and for CompX mice, on their receiver or their cable, the mouse's model and
firmware, its polling rate and DPI (e.g. "ATK A9 Ultra · 8000 Hz · 1600 DPI ·
stage 2/6"), and a battery bar that says when it is charging. Right-click opens
`hub.atk.pro` (as do the panel's buttons) through `omarchy-launch-webapp`, so it
opens in a Chromium-based browser even when the default browser is Firefox,
which has no WebHID. A banner at the top, and the bolt's urgent color, flag the one
thing that needs you, most urgent first: probe failure, device access not set
up or not working (its **Set up access** button runs the plugin's
`setup/atk-hub-setup` in Omarchy's floating terminal), a device in update mode
(don't unplug), or newer firmware for a mouse or keyboard. In the popup, j/k or the arrow keys
walk the buttons, Enter presses one, R checks again, Esc closes. Colors, corners
and fonts follow the active Omarchy theme; text follows the system language
(English, Chinese, French, German, Japanese, Portuguese, Spanish; others fall
back to English).

`omarchy plugin add` or `install.sh` puts it in `~/.config/omarchy/plugins/`; by hand:

```bash
mkdir -p ~/.config/omarchy/plugins
cp -r omarchy-plugin/jacob.atk-hub ~/.config/omarchy/plugins/
```

**When it looks.** The status probe (`atk-hub-probe`, in the plugin directory)
runs when an ATK device is plugged in or removed (`udevadm monitor`), when the
popup opens and then every 15 s while it stays open, and every 5 minutes in the
background only for the battery warning. With several monitors one bar does
the work and the others mirror it.

**Settings** (Omarchy's widget settings):

| Setting | Default | |
|---|---|---|
| Check interval while the panel is open | 15 s | 5–300 s |
| Low-battery notification | on | at 20% and 10% (critical), once per drop, through `omarchy-notification-send` |
| Hide the bar icon when no ATK device is connected | off | it reappears on plug-in |
| Show next to the bar icon | None | Battery (the lowest among connected mice), DPI or polling rate, like Omarchy's power widget; updated on plug-in, while the panel is open, and every 5 minutes |

The probe recognises devices from `devices.json` and needs the ACLs from the
udev rule. It only opens hidraw nodes of ATK devices, and only sends read
commands: to CompX receivers and mice, and to the VIA interface of VIA
keyboards (found from its HID report descriptor; a keyboard's other interfaces
are never written to). Other devices show name and state.

**Firmware updates.** The newest firmware of each device comes from ATK's own
firmware server, which `tools/sync-devices.py` asks the way the hub does
(`api-hub-cloud.atk.pro/firmware/<vid>/<pid>/<firmware tag>`) and stores in
`devices.json` as `latestFw`; the weekly sync proposes a new version as a pull
request. The panel itself never goes online. Versions are compared as the hub
compares them (numbers between the dots); a mouse through its receiver gets the
version of the model the receiver names. Without a known newest version no
update is claimed and the firmware badge shows no ✓.

What is read, and how it is decoded, follows hub.atk.pro's own code: the
commands (receiver firmware `0x1D`, which mouse is paired `0x10`, battery
`0x04`, settings memory `0x08`), versions in hex as the hub shows them, the
mouse model and sensor from the CID/MID the receiver reports (looked up in
`devices.json`, which `tools/sync-devices.py` fills from the hub), and the DPI
formula of each sensor. The probe's DPI decoding gives the hub's results for
every possible stage on the PAW3950Ultra (A9 Ultra), PAW3950/3395 family,
CORE26K and PAW3955; sensors the hub decodes from lookup tables (PAW3311,
PAW3315, PAW3395SE) show the DPI stage only. The memory layout follows
[hrtz](https://github.com/azaek/hrtz/blob/main/docs/PROTOCOL.md). Every value in
that memory carries a check byte; one that doesn't check out, or a code the hub
doesn't list, is not shown rather than guessed. A mouse model is named only when
its CID/MID fits one model. Keyboard battery is not shown: the hub doesn't read
it either. These reads are not yet confirmed on real hardware
(`tools/report.sh` collects what's needed); a charging mouse gets no low-battery
notification.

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
| Bar widget missing; shell log says `Plugin widget jacob.atk-hub failed: ... File name case mismatch` | The shell cached the plugin directory before a file rename. `omarchy-restart-shell` (reinstalling does not clear it). |

## Reporting a problem

```bash
tools/report.sh
```

writes `atk-hub-report.txt`: system and Omarchy versions, `tools/verify.sh`,
the ATK hidraw nodes with their permissions, ACLs and udev tags, the installed
plugin compared with the repo, the probe's output, and the shell log lines
mentioning the plugin. It also includes `atk-hub-probe --raw`: what each CompX
receiver and wired CompX mouse answers to every read-only question, in hex,
including the DPI stages the panel doesn't decode yet. The script changes
nothing and needs no sudo. Keep the mouse awake while it runs, then attach the
file to an issue along with a screenshot of the open panel.

### Capturing what the hub sends a keyboard

Battery and firmware of keyboards such as the ATK68 RX use a protocol this
project can't read yet. A USB capture of the hub reading them helps:

```bash
sudo pacman -S --needed wireshark-cli
sudo modprobe usbmon
lsusb -d 373b:                                # note the keyboard's Bus, e.g. 003
sudo tshark -i usbmon3 -w atk68.pcapng        # usbmon<Bus number>
```

Open hub.atk.pro, wait until the keyboard's battery and firmware version show,
then stop with Ctrl+C. **Don't type on that keyboard while capturing:**
keystrokes are captured too. Use another keyboard, or the mouse only.

## Related work

- [atk-hub-linux](https://github.com/GuilhermeDosSantosSantana/atk-hub-linux) —
  chooser-only bridge for `373b:1216` (no bootloader PIDs, no policy).
- [CachyOS thread](https://www.reddit.com/r/cachyos/comments/1vzpu7w/) —
  manual `setfacl` workaround (session-only; lost on replug).
- [hrtz PROTOCOL.md](https://github.com/azaek/hrtz/blob/main/docs/PROTOCOL.md) —
  CompX mouse protocol notes; the memory layout used here.

## Development

Python tooling is managed with [uv](https://docs.astral.sh/uv/); users never
need it, because the probe uses only the standard library and runs on the
system `python3` (3.11+).

```bash
uv sync                                         # ruff and coverage, pinned in uv.lock
uv run coverage run -m unittest discover -s tests   # no hardware needed
uv run coverage report                          # fails below 100% (lines and branches)
uv run ruff check && uv run ruff format --check
shellcheck -x install.sh tools/verify.sh tools/report.sh omarchy-plugin/jacob.atk-hub/setup/atk-hub-setup
```

CI runs the same on Python 3.11 and 3.14.

Releases: bump `version` in `omarchy-plugin/jacob.atk-hub/manifest.json` and
`pyproject.toml`, then push a tag `v<version>`. The release workflow checks the
tag matches both and publishes a GitHub release with generated notes.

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

`--check` fails on any QML warning or a wrong banner/device count in any of six
states (update, asleep, no access, update mode, empty, probe crash). Each shot
runs two bars, as on two monitors, and also checks that only one hotplug
watcher starts, that a hotplug event and the second bar's refresh both reach
the probe, that the second bar mirrors the first, and that a 9% battery sends
exactly one notification, and that "Open hub" launches `omarchy-launch-webapp`.
It then runs `omarchy plugin validate`, Omarchy's own manifest check. CI runs
it on every push and weekly, so a change in Omarchy's shell API shows up there.

## License

MIT. No ATK binaries are redistributed; the policy files only name USB IDs.
