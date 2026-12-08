#!/usr/bin/env python3
"""Render the panel with Omarchy's real shell code, the system's Omarchy
theme and the real probe, without Omarchy: on any machine with Python, or in CI.

What is real: the plugin, qs.Commons and qs.Ui from Omarchy's repo (Color,
Style, Border, Button, PanelHero, Panel, Translations, ...), the active Omarchy
theme (~/.local/state/omarchy/current/theme; without one, Omarchy's built-in
default palette, as the shell itself falls back), and atk-hub-probe (run on
fake hidraw nodes, see probe_fake.py).
What is a stand-in: the Quickshell runtime (file reads, processes, env; in
quickshell/) and KeyboardPanel, which needs a Wayland layer-shell window.

  uv run --group preview tools/preview/render.py            # PNGs in preview-out/
  uv run --group preview tools/preview/render.py --check    # also fail on any QML
                                                            # warning, wrong state, or
                                                            # `omarchy plugin validate` error
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLUGIN = ROOT / "omarchy-plugin" / "jacob.atk-hub"
OMARCHY_REPO = "https://github.com/omacom/omarchy.git"
# Commons singletons the panel never touches whose real versions need
# PipeWire or input devices.
UNUSED_SINGLETONS = ["AudioNodes", "InputDevices", "InputMethodState", "UntypedInput"]

# name -> (probe scenario, expected banner, expected device count, expected
#          low-battery notifications; the flashing scenario's mouse is at 9%)
SHOTS = {
    "update": ("update", "mouseUpdate", 2, 0),
    "asleep": ("asleep", "", 2, 0),
    "denied": ("denied", "denied", 2, 0),
    "not-set-up": ("notsetup", "notSetUp", 2, 0),  # added with omarchy plugin add
    "flashing": ("flashing", "flashing", 2, 1),
    "empty": ("empty", "", 0, 0),
    "charging": ("charging", "", 2, 0),  # 15%, charging: no notification
    "wired": ("wired", "", 2, 0),  # A9 Ultra on its cable
    "keyboard-update": ("kbupdate", "keyboardUpdate", 2, 0),
    "probe-broken": ("broken", "probeFailed", 0, 0),
}
# Console lines a shot is meant to print.
EXPECTED_LOGS = {"probe-broken": ["unreadable probe output"]}

MAIN_QML = """import QtQuick
import QtQuick.Window
import qs.Commons as Commons
import "{plugin}" as Plugin
Window {{
  width: 470; height: 600; visible: true
  color: Qt.darker(Commons.Color.background, 1.15)
  Rectangle {{ width: parent.width; height: 34; color: Commons.Color.bar.background }}
  Plugin.AtkPanel {{
    id: panel
    objectName: "atkPanel"
    x: 16; y: 3
    Component.onCompleted: panel.open()
  }}
  // a second bar, as on a second monitor: must mirror the first, not probe.
  // It shows a label beside the bolt; the check walks every choice.
  Plugin.AtkPanel {{
    objectName: "atkPanel2"
    x: 1000; y: 3
    settings: ({{ barLabel: "Battery" }})
  }}
}}
"""


def omarchy_checkout(path, ref):
    if not (path / "shell").is_dir():
        subprocess.run(
            [
                "git",
                "clone",
                "-q",
                "--depth",
                "1",
                "--filter=blob:none",
                "--sparse",
                "-b",
                ref,
                OMARCHY_REPO,
                str(path),
            ],
            check=True,
        )
    # shell/: the code the panel runs on; bin/: omarchy-plugin-validate
    subprocess.run(["git", "-C", str(path), "sparse-checkout", "set", "shell", "bin"], check=True)
    return path


def build_tree(omarchy, work):
    """Import tree: Omarchy's qs.Commons + qs.Ui, plus the stand-ins."""
    imports = work / "imports"
    shutil.copytree(omarchy / "shell" / "Commons", imports / "qs" / "Commons")
    shutil.copytree(omarchy / "shell" / "Ui", imports / "qs" / "Ui")
    shutil.copytree(HERE / "quickshell", imports / "Quickshell")
    shutil.copy(HERE / "KeyboardPanel.qml", imports / "qs" / "Ui" / "KeyboardPanel.qml")
    for name in UNUSED_SINGLETONS:
        (imports / "qs" / "Commons" / f"{name}.qml").write_text(
            "pragma Singleton\nimport QtQuick\nQtObject {}\n"
        )
    (work / "main.qml").write_text(MAIN_QML.format(plugin=PLUGIN.as_uri()))
    return imports


def render_one(shot, work, out):
    """Child process: one Qt engine per process (the Python bridge is a
    per-engine singleton). Prints problems; exit code 1 if any."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["QT_QUICK_BACKEND"] = "software"
    import shiboken6
    from PySide6.QtCore import (
        QMetaObject,
        QObject,
        QTimer,
        QtMsgType,
        QUrl,
        Slot,
        qInstallMessageHandler,
    )
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
    from PySide6.QtQuick import QQuickWindow

    scenario, want_notice, want_count, want_notifications = SHOTS[shot]
    probe_runs, watchers, notifications, launched = [], [], [], []

    class Bridge(QObject):
        @Slot(str, result=str)
        def env(self, name):
            return os.environ.get(name, "")  # real HOME: the system's Omarchy theme

        @Slot(str, result="QVariant")
        def read(self, path):
            try:
                return Path(path).read_text(encoding="utf-8")
            except OSError:
                return None

        @Slot("QVariantList", result="QVariantMap")
        def run(self, cmd):
            cmd = [str(c) for c in cmd]
            if cmd and cmd[0].endswith("/atk-hub-probe"):
                probe_runs.append(cmd)
                r = subprocess.run(
                    [sys.executable, str(HERE / "probe_fake.py"), scenario],
                    capture_output=True,
                    text=True,
                )
                return {"stdout": r.stdout, "code": r.returncode}
            if cmd and cmd[0] == "udevadm":
                watchers.append(cmd)
                # what `udevadm monitor` prints when a device is plugged in
                return {
                    "stdout": "monitor will print the received events for:\n"
                    "UDEV - the event which udev sends out after rule processing\n\n"
                    "UDEV  [5312.120117] add      /devices/pci0000:00/0000:00:14.0/usb1/"
                    "1-3/1-3:1.2/0003:373B:101B.0007/hidraw/hidraw5 (hidraw)\n",
                    "code": 0,
                }
            return {"stdout": "", "code": 127}  # hyprctl & co.: not available here

        @Slot("QVariantList")
        def exec(self, cmd):
            cmd = [str(c) for c in cmd]
            if cmd and cmd[0] == "omarchy-notification-send":
                notifications.append(cmd)
            else:
                launched.append(cmd)

    logs = []

    def on_message(mode, ctx, msg):
        # warnings and errors only; qt.qpa.* is the host platform (fonts, display)
        if mode in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
            return
        if (ctx.category or "").startswith("qt.qpa"):
            return
        logs.append(msg)

    qInstallMessageHandler(on_message)
    app = QGuiApplication([sys.argv[0]])
    bridge = Bridge()
    qmlRegisterSingletonInstance(Bridge, "Preview", 1, 0, "Bridge", bridge)
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(work / "imports"))
    engine.warnings.connect(lambda ws: logs.extend(w.toString() for w in ws))
    engine.load(QUrl.fromLocalFile(str(work / "main.qml")))
    problems = []
    if not engine.rootObjects():
        problems.append("did not load")
    else:
        root = engine.rootObjects()[0]
        win = shiboken6.wrapInstance(shiboken6.getCppPointer(root)[0], QQuickWindow)

        def poke():
            # the second bar asks for a refresh: the leader probes, again
            QMetaObject.invokeMethod(root.findChild(QObject, "atkPanel2"), "refresh")
            QTimer.singleShot(600, finish)

        def finish():
            win.grabWindow().save(str(out / f"{shot}.png"))
            panel = root.findChild(QObject, "atkPanel")
            mirror = root.findChild(QObject, "atkPanel2")
            notice = panel.property("notice")
            count = len(panel.property("devices").toVariant())
            if notice != want_notice:
                problems.append(f"banner {notice!r}, expected {want_notice!r}")
            if count != want_count:
                problems.append(f"{count} devices, expected {want_count}")
            devices = mirror.property("devices").toVariant()
            if len(devices) != count:
                problems.append("second bar does not mirror the first")
            # every bar label choice shows the probe's number, or nothing
            batteries = [d["battery"] for d in devices if d["battery"] >= 0]
            mouse = next((d for d in devices if d["dpi"] > 0 or d["pollingRate"] > 0), None)
            for choice, number in (
                ("None", None),
                ("Battery", min(batteries) if batteries else None),
                ("DPI", mouse and mouse["dpi"] or None),
                ("Polling rate", mouse and mouse["pollingRate"] or None),
            ):
                mirror.setProperty("settings", {"barLabel": choice})
                text = mirror.property("barText")
                digits = "".join(c for c in text if c.isdigit())
                if digits != ("" if number is None else str(number)):
                    problems.append(f"bar label {choice!r} shows {text!r}, expected {number}")
            if len(watchers) != 1:
                problems.append(f"{len(watchers)} hotplug watchers started, expected 1")
            # startup, the hotplug event, and the second bar's refresh
            if len(probe_runs) < 3:
                problems.append(f"{len(probe_runs)} probe runs, expected 3")
            if len(notifications) != want_notifications:
                problems.append(
                    f"{len(notifications)} notifications, expected {want_notifications}"
                )
            # the hub must open in a Chromium-based browser (WebHID), not xdg-open
            QMetaObject.invokeMethod(panel, "openHub")
            if launched != [["omarchy-launch-webapp", "https://hub.atk.pro/"]]:
                problems.append(f"Open hub launched {launched}")
            # Set up access: the plugin's own setup script, in Omarchy's terminal
            QMetaObject.invokeMethod(panel, "setUpAccess")
            setup = launched[-1]
            script = setup[-1].removeprefix("bash '").removesuffix("'")
            if setup[0] != "omarchy-launch-floating-terminal-with-presentation" or not (
                script.endswith("/setup/atk-hub-setup") and Path(script).is_file()
            ):
                problems.append(f"Set up access launched {setup}")
            action = panel.property("noticeAction")
            if (action == "setup") != (want_notice in ("notSetUp", "denied")):
                problems.append(f"banner button {action!r} for {want_notice!r}")
            app.quit()

        QTimer.singleShot(900, poke)
        app.exec()
    expected = EXPECTED_LOGS.get(shot, [])
    problems += [m for m in logs if not any(e in m for e in expected)]
    for p in problems:
        print(f"  {shot}: {p}")
    return 1 if problems else 0


def qmllint_problems(imports):
    """qmllint warnings in the plugin's QML, but for Style.font's members."""
    import PySide6

    qmllint = Path(PySide6.__file__).parent / "qmllint"
    files = sorted(str(p) for p in PLUGIN.glob("*.qml"))
    r = subprocess.run([str(qmllint), "-I", str(imports), *files], capture_output=True, text=True)
    lines = (r.stdout + r.stderr).splitlines()
    problems = []
    for i, line in enumerate(lines):
        if not line.startswith("Warning"):
            continue
        source = lines[i + 1] if i + 1 < len(lines) else ""
        if 'not found on type "QObject" [missing-property]' in line and "Style.font." in source:
            continue
        problems.append(line.replace(str(PLUGIN) + "/", ""))
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "preview-out")
    ap.add_argument(
        "--omarchy",
        type=Path,
        default=ROOT / ".cache" / "omarchy",
        help="Omarchy checkout (cloned here if missing)",
    )
    ap.add_argument("--ref", default="quattro", help="Omarchy branch to clone")
    ap.add_argument("--check", action="store_true", help="exit 1 on any warning or wrong state")
    ap.add_argument("--shot", help=argparse.SUPPRESS)
    ap.add_argument("--work", type=Path, help=argparse.SUPPRESS)
    args = ap.parse_args()

    omarchy = args.omarchy.resolve()
    if args.shot:
        sys.exit(render_one(args.shot, args.work, args.out))

    omarchy_checkout(omarchy, args.ref)
    args.out.mkdir(parents=True, exist_ok=True)
    failed = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        imports = build_tree(omarchy, work)
        # the marketplace asks for qmllint against Omarchy's shell; its one
        # warning every third-party plugin gets (Style.font is declared as a
        # plain QtObject, so its members are unknown outside qs/) is allowed
        problems = qmllint_problems(imports)
        for p in problems:
            print(f"  {p}")
        print(f"{'FAIL' if problems else 'ok  '} qmllint")
        if problems:
            failed.append("qmllint")
        for shot in SHOTS:
            r = subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--shot",
                    shot,
                    "--work",
                    str(work),
                    "--omarchy",
                    str(omarchy),
                    "--out",
                    str(args.out),
                ]
            )
            print(f"{'FAIL' if r.returncode else 'ok  '} {shot}")
            if r.returncode:
                failed.append(shot)
    print(f"PNGs in {args.out}")
    # Omarchy's own manifest check, the one `omarchy plugin add` runs
    r = subprocess.run(["bash", str(omarchy / "bin" / "omarchy-plugin-validate"), str(PLUGIN)])
    print(f"{'FAIL' if r.returncode else 'ok  '} omarchy plugin validate")
    if r.returncode:
        failed.append("omarchy plugin validate")
    if args.check and failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
