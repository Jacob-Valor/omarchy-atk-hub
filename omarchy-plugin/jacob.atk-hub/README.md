# ATK Peripherals for Omarchy

An [Omarchy](https://omarchy.org) bar widget for ATK keyboards, mice and
receivers. Click the bolt for one card per connected device: firmware (with a
⬆ when ATK has a newer one), mouse battery and charging, polling rate and DPI.
It opens <https://hub.atk.pro/> in a Chromium-based browser for settings and
firmware updates.

![The panel](preview.png)

## Install

```bash
omarchy plugin add https://github.com/Jacob-Valor/omarchy-atk-hub-plugin.git --enable
```

Then click the bolt and **Set up access**. A terminal opens and installs, with
your sudo password:

- `/etc/udev/rules.d/71-atk-hidraw.rules`, so your user can read ATK devices
  (the panel needs this), and
- a WebHID policy for each installed Chromium-based browser (Chrome, Chromium,
  Brave, Edge), so hub.atk.pro can open them without a prompt per device.

The same by hand: `~/.config/omarchy/plugins/jacob.atk-hub/setup/atk-hub-setup`
(`--no-policy` skips the browser policy). Restart your browser afterwards.

## Use

- **Click** the bolt: the panel. j/k or the arrow keys walk its buttons, Enter
  presses one, R checks again, Esc closes.
- **Right-click**: opens hub.atk.pro.
- A banner flags what needs you: access not set up, a device being flashed,
  or newer firmware.
- **Settings** (Omarchy's widget settings): check interval, low-battery
  notifications at 20% and 10%, hide the icon when nothing is connected, and
  what to show next to the icon (battery, DPI or polling rate).

The widget only reads: it never changes a device's settings or firmware. The
newest firmware versions ship with the plugin (from ATK's firmware server,
refreshed weekly upstream); the widget itself never goes online.

## Dependencies

- Omarchy with the Quickshell shell and its plugins; checked in CI against
  Omarchy's current shell code (`quattro` branch), weekly
- `python3` 3.11 or newer (standard library only) and `udevadm`, both part of
  Omarchy's base system
- `sudo`, once, for **Set up access**
- A Chromium-based browser for hub.atk.pro (Firefox has no WebHID); the panel
  opens it with `omarchy-launch-webapp`

## Update

```bash
omarchy plugin update jacob.atk-hub
```

If an update changes which files the plugin consists of (a rename such as
`Panel.qml` → `AtkPanel.qml`), the running Omarchy shell can keep its cached
listing of the plugin directory and refuse the new entry point:

```text
Plugin widget jacob.atk-hub failed: .../AtkPanel.qml: File name case mismatch
```

The widget then stays off the bar and reinstalling the plugin does not help.
Run once:

```bash
omarchy-restart-shell
```

That is Qt's per-process QML directory cache, not plugin state: a fresh shell
reads the directory again and loads the widget.

## Remove

Remove the device access first (it lives in `/etc`), then the plugin:

```bash
~/.config/omarchy/plugins/jacob.atk-hub/setup/atk-hub-setup --uninstall
omarchy plugin remove jacob.atk-hub
```

Replug ATK devices afterwards to drop access granted before.

## Source

This repository is published automatically from
[omarchy-atk-hub](https://github.com/Jacob-Valor/omarchy-atk-hub), where the
code, documentation, issues and pull requests live. MIT licensed.
