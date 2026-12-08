# ATK Peripherals for Omarchy

An [Omarchy](https://omarchy.org) bar widget for ATK keyboards, mice and
receivers: one card per connected device with firmware, mouse battery
(charging, low-battery notifications), polling rate and DPI stage, and a button
that opens <https://hub.atk.pro/> in a Chromium-based browser.

```bash
omarchy plugin add https://github.com/Jacob-Valor/omarchy-atk-hub-plugin.git --enable
```

Then click the bolt and **Set up access**: a terminal installs the udev rule and
the WebHID browser policy the panel and the hub need (`setup/atk-hub-setup`,
asks for your sudo password). Update with `omarchy plugin update jacob.atk-hub`.

This repository is published automatically from
[omarchy-atk-hub](https://github.com/Jacob-Valor/omarchy-atk-hub), where the
code, documentation, issues and pull requests live.
