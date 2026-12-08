pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "."
import "Store.js" as Store

// Bar widget + popup for ATK peripherals, built from Omarchy's own kit
// (qs.Ui Button, PanelHero, KeyboardPanel, PanelKeyCatcher). `Button` below is
// qs.Ui's: it shadows QtQuick.Controls', which is imported for ScrollBar only.
// Colors come from Omarchy's palette (foreground, accent, warning, urgent;
// there is no green) and corners from Style.cornerRadius, which follows
// Hyprland's rounding (square on Omarchy's default).
Panel {
  id: root
  moduleName: "jacob.atk-hub"
  ipcTarget: "jacob.atk-hub"
  manageIpc: false   // the handler below answers the standard verbs plus refresh

  // ---- device state: the leader's probe results, mirrored to every copy ----
  property bool probeOk: true
  property string access: "ok"   // ok | denied
  property bool accessSetUp: true // the udev rule is installed
  property var devices: []       // one entry per connected device, see atk-hub-probe
  property string lastProbe: ""
  property bool probePending: false
  property bool permissionRetried: false
  // set by Store.js: this copy runs the probe, watcher and notifications
  property bool leading: false
  // set by Store.js: the popup is open on some monitor
  property bool anyPanelOpen: false

  // ---- settings (manifest.json barWidget.schema) ----
  readonly property int refreshIntervalSec:
    Math.max(5, Math.min(300, Number(setting("refreshIntervalSec", 15)) || 15))
  readonly property bool lowBatteryWarning: setting("lowBatteryWarning", true) === true
  readonly property bool hideWhenEmpty: setting("hideWhenEmpty", false) === true
  // what to show beside the bolt: None | Battery | DPI | Polling rate
  readonly property string barLabel: String(setting("barLabel", "None"))
  // lowest mouse battery among connected receivers, -1 when none reports one
  readonly property int barBattery: devices.reduce(
    (low, d) => d.battery >= 0 && (low < 0 || d.battery < low) ? d.battery : low, -1)
  readonly property var barMouse: devices.find(d => d.dpi > 0 || d.pollingRate > 0)
  readonly property string barText: {
    switch (barLabel) {
    case "Battery":
      return barBattery >= 0 ? Commons.I18n.formatNumber(barBattery) + "%" : ""
    case "DPI":
      return barMouse && barMouse.dpi > 0
        ? tr("receiver.dpi", Commons.I18n.formatNumber(barMouse.dpi)) : ""
    case "Polling rate":
      return barMouse && barMouse.pollingRate > 0
        ? tr("receiver.pollingRate", Commons.I18n.formatNumber(barMouse.pollingRate)) : ""
    }
    return ""
  }
  // With the popup closed, only the battery warning and a bar label need to
  // look (hotplug events cover the rest), so they are the only background check.
  readonly property int backgroundIntervalSec: 300
  readonly property bool backgroundCheck: lowBatteryWarning || barLabel !== "None"
  readonly property var batteryThresholds: [10, 20]

  // ---- keyboard cursor: j/k or arrows walk the buttons, Enter presses ----
  property bool cursorActive: false
  property string cursorKey: "openHub"
  readonly property var cursorKeys:
    (noticeAction !== "" ? [noticeAction] : []).concat(["openHub", "recheck"])
  onCursorKeysChanged: if (cursorKeys.indexOf(cursorKey) < 0) cursorKey = cursorKeys[0]

  // The probe and the access setup ship inside the plugin directory.
  function pluginFile(name) {
    return decodeURIComponent(Qt.resolvedUrl(name).toString().replace(/^file:\/\//, ""))
  }
  readonly property string probePath: pluginFile("atk-hub-probe")
  readonly property string setupPath: pluginFile("setup/atk-hub-setup")

  readonly property var flashing: devices.find(d => d.state === "bootloader")
  readonly property var outdated: devices.find(d => d.mouseUpdate)
  readonly property var outdatedKeyboard: devices.find(d => d.firmwareUpdate)

  // One banner at most, most urgent first.
  readonly property string notice:
    !probeOk ? "probeFailed"
    : !accessSetUp ? "notSetUp"
    : access === "denied" ? "denied"
    : flashing ? "flashing"
    : outdated ? "mouseUpdate"
    : outdatedKeyboard ? "keyboardUpdate"
    : ""
  readonly property bool noticeIsError:
    notice === "probeFailed" || notice === "notSetUp" || notice === "denied"
  // the banner's button, also first in the keyboard cursor's order
  readonly property string noticeAction:
    notice === "mouseUpdate" || notice === "keyboardUpdate" ? "update"
    : notice === "notSetUp" || notice === "denied" ? "setup"
    : ""

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight
  visible: !hideWhenEmpty || devices.length > 0 || notice !== ""

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // Registering may make this copy the leader, which starts the watcher and
  // the first probe (onLeadingChanged).
  Component.onCompleted: Store.register(root)
  Component.onDestruction: Store.unregister(root)

  onOpenedChanged: {
    Store.setOpen(root, opened)
    if (opened) {
      cursorActive = false
      cursorKey = cursorKeys[0]
      Store.requestRefresh()
    }
  }

  function syncFromStore(s) {
    probeOk = s.probeOk
    access = s.access
    accessSetUp = s.accessSetUp
    devices = s.devices
    lastProbe = s.lastProbe
  }

  // Only the leader runs the probe; any other copy asks it to.
  function refresh() {
    if (!leading) { Store.requestRefresh(); return }
    if (probeProc.running) { probePending = true; return }
    probeProc.running = true
  }

  function setCursor(key) {
    cursorActive = true
    cursorKey = key
  }

  function moveCursor(step) {
    const i = Math.max(0, cursorKeys.indexOf(cursorKey))
    cursorKey = cursorKeys[Math.max(0, Math.min(cursorKeys.length - 1, i + step))]
  }

  function activateCursor() {
    activate(cursorKey)
  }

  function activate(key) {
    switch (key) {
    case "update": openHubFirmware(); break
    case "setup": setUpAccess(); break
    case "openHub": openHub(); break
    case "recheck": refresh(); break
    }
  }

  // In Omarchy's floating terminal, so the sudo password prompt is visible.
  // The udev reload it ends with makes the hotplug watcher look again.
  function setUpAccess() {
    Quickshell.execDetached([
      "omarchy-launch-floating-terminal-with-presentation",
      "bash '" + setupPath.replace(/'/g, "'\\''") + "'"])
  }

  function notifyLowBattery() {
    if (!lowBatteryWarning) return
    const alerts = Store.batteryAlerts(devices, batteryThresholds)
    for (let i = 0; i < alerts.length; i++) {
      const a = alerts[i]
      Quickshell.execDetached([
        "omarchy-notification-send", "--app-name", "ATK HUB", "-g", "󰂃",
        "-u", a.level <= 10 ? "critical" : "normal",
        tr("notify.lowBattery", a.device.battery), a.device.name])
    }
  }

  // strings.t() with one %1 filled in. Until the catalog has loaded, t()
  // returns the bare key; .arg() on that would warn, so it is left as is.
  function tr(key, value) {
    const s = strings.t(key)
    return s.indexOf("%1") >= 0 ? s.arg(value) : s
  }

  // WebHID only exists in Chromium-based browsers: omarchy-launch-webapp opens
  // the hub in one (as an app window) even when the default browser is Firefox.
  function openHubAt(url) {
    Quickshell.execDetached(["omarchy-launch-webapp", url])
  }

  function openHub() {
    openHubAt("https://hub.atk.pro/")
  }

  function openHubFirmware() {
    openHubAt("https://hub.atk.pro/?tab=firmware")
  }

  function noticeTitle() {
    switch (notice) {
    case "probeFailed": return strings.t("notice.probeFailed")
    case "notSetUp": return strings.t("notice.notSetUp")
    case "denied": return strings.t("notice.denied")
    case "flashing": return tr("notice.flashing", flashing.name)
    case "mouseUpdate": return tr("notice.mouseUpdate", outdated.mouseLatestFw)
    case "keyboardUpdate": return tr("notice.keyboardUpdate", outdatedKeyboard.firmwareLatest)
    }
    return ""
  }

  function noticeSubtitle() {
    switch (notice) {
    case "probeFailed": return strings.t("notice.probeFailedSub")
    case "notSetUp": return strings.t("notice.notSetUpSub")
    case "denied": return strings.t("notice.deniedSub")
    case "flashing": return strings.t("notice.flashingSub")
    case "mouseUpdate": return tr("notice.mouseUpdateSub", outdated.mouseFw)
    case "keyboardUpdate": return tr("notice.keyboardUpdateSub", outdatedKeyboard.firmware)
    }
    return ""
  }

  function deviceStatus(d) {
    if (d.state === "bootloader") return "warn"
    return d.mouseState === "asleep" ? "off" : "ok"
  }

  function deviceSubtitle(d) {
    if (d.state === "bootloader") return strings.t("device.updateMode")
    const parts = [strings.t("kind." + d.kind)]
    if (d.receiverFw !== "") parts.push(tr("receiver.firmware", d.receiverFw))
    const lines = [parts.join(" · ")]
    // what the mouse reports about itself, when it could be read
    const mouse = []
    if (d.mouseName) mouse.push(d.mouseName)
    if (d.pollingRate > 0) mouse.push(tr("receiver.pollingRate", Commons.I18n.formatNumber(d.pollingRate)))
    if (d.dpi > 0) {
      const dpi = Commons.I18n.formatNumber(d.dpi)
      mouse.push(tr("receiver.dpi", d.dpiY > 0 && d.dpiY !== d.dpi
        ? dpi + "×" + Commons.I18n.formatNumber(d.dpiY) : dpi))
      mouse.push(tr("receiver.stage", d.dpiStage + "/" + d.dpiStages))
    } else if (d.dpiStages > 0) {
      mouse.push(tr("receiver.dpiStage", d.dpiStage + "/" + d.dpiStages))
    }
    if (mouse.length > 0) lines.push(mouse.join(" · "))
    // the hint gets its own line so it never wraps mid-phrase
    if (d.mouseState === "asleep") lines.push(strings.t("receiver.mouseAsleep"))
    return lines.join("\n")
  }

  // The firmware badge of a mouse or keyboard: ✓ only when the newest version
  // is known, ⬆ when it is newer.
  function firmware(d) {
    return d.mouseFw !== ""
      ? { installed: d.mouseFw, latest: d.mouseLatestFw, update: d.mouseUpdate }
      : { installed: d.firmware, latest: d.firmwareLatest, update: d.firmwareUpdate }
  }

  function firmwareBadge(d) {
    const fw = firmware(d)
    if (!fw.installed) return ""
    if (fw.update) return fw.installed + " ⬆"
    return fw.latest ? fw.installed + " ✓" : fw.installed
  }

  function firmwareTone(d) {
    const fw = firmware(d)
    return fw.update ? Commons.Color.warning : fw.latest ? Commons.Color.accent : Commons.Color.muted
  }

  Commons.ShellIpc {
    target: root.ipcTarget
    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { root.toggle() }
    function refresh(): void { root.refresh() }
  }

  Process {
    id: probeProc
    command: [root.probePath]
    stdout: StdioCollector {
      onStreamFinished: {
        const next = { probeOk: true, access: "ok", accessSetUp: true, devices: [], lastProbe: "" }
        try {
          const s = JSON.parse(text.trim())
          next.access = s.access
          next.accessSetUp = s.accessSetUp !== false
          next.devices = s.devices
        } catch (e) {
          console.warn("jacob.atk-hub: unreadable probe output:", e)
          next.probeOk = false
        }
        next.lastProbe = Qt.formatTime(new Date(), "HH:mm:ss")
        Store.publish(next)
        root.notifyLowBattery()
        // udev can grant the ACL a moment after the device appears: look once more
        if (next.access === "denied" && !root.permissionRetried) {
          root.permissionRetried = true
          permissionRetry.restart()
        } else if (next.access === "ok") {
          root.permissionRetried = false
        }
        if (root.probePending) { root.probePending = false; Qt.callLater(root.refresh) }
      }
    }
  }

  // ---- when to look: on plug/unplug, while the popup is open, and (for the
  // battery warning only) every few minutes in the background ----
  Process {
    id: hotplugWatch
    property int failures: 0
    command: ["udevadm", "monitor", "--udev", "--subsystem-match=hidraw"]
    stdout: SplitParser {
      // "UDEV  [123.456] add      /devices/.../hidraw/hidraw5 (hidraw)"
      onRead: function(line) {
        hotplugWatch.failures = 0
        if (/\s(add|remove)\s/.test(line)) hotplugDebounce.restart()
      }
    }
    // Restart a watcher that stopped, backing off to a minute if it keeps failing.
    onExited: {
      if (!root.leading) return
      failures += 1
      watchRestart.interval = Math.min(60000, 1000 * Math.pow(2, failures))
      watchRestart.restart()
    }
  }

  // A device brings several hidraw nodes at once: probe once the burst settles.
  Timer { id: hotplugDebounce; interval: 500; onTriggered: root.refresh() }
  Timer { id: permissionRetry; interval: 1500; onTriggered: root.refresh() }
  Timer { id: watchRestart; onTriggered: if (root.leading) hotplugWatch.running = true }

  Timer {
    interval: root.refreshIntervalSec * 1000
    running: root.leading && root.anyPanelOpen
    repeat: true
    onTriggered: root.refresh()
  }

  Timer {
    interval: root.backgroundIntervalSec * 1000
    running: root.leading && root.backgroundCheck && !root.anyPanelOpen
    repeat: true
    onTriggered: root.refresh()
  }

  onLeadingChanged: {
    hotplugWatch.running = leading
    if (leading) refresh()
  }

  // ---- bar icon ----
  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    tooltipText: strings.t("tooltip")
    // like Omarchy's power widget: a label beside the icon, not on a vertical bar
    labelText: vertical ? "" : root.barText
    iconComponent: Component {
      Item {
        AtkMark {
          anchors.centerIn: parent
          width: button.iconSize
          height: button.iconSize
          foreground: root.barForeground
          active: root.notice !== ""
          // same severity as the banner: warning for updates, urgent for errors
          alertColor: root.noticeIsError ? Commons.Color.urgent : Commons.Color.warning
        }
      }
    }
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.openHub()
      else root.toggle()
    }
  }

  // ---- building blocks ----

  // filled = live, hollow = asleep / absent (a true circle keeps its radius)
  component StatusDot: Rectangle {
    property string status: "off"   // ok | warn | off
    readonly property color tone: status === "ok" ? Commons.Color.accent
      : status === "warn" ? Commons.Color.warning : Commons.Color.muted
    implicitWidth: Style.space(8)
    implicitHeight: Style.space(8)
    radius: width / 2
    color: status === "off" ? "transparent" : tone
    border.width: status === "off" ? 1.5 : 0
    border.color: tone
  }

  // firmware tag; small elements cap the theme radius at 4
  component Badge: Rectangle {
    id: badge
    property alias text: badgeLabel.text
    property color tone: Commons.Color.muted
    implicitWidth: badgeLabel.implicitWidth + 2 * Style.space(6)
    implicitHeight: badgeLabel.implicitHeight + 2 * Style.space(2)
    radius: Math.min(4, Style.cornerRadius)
    color: "transparent"
    border.width: 1
    border.color: badge.tone
    Text {
      id: badgeLabel
      anchors.centerIn: parent
      textFormat: Text.PlainText
      color: badge.tone
      font.family: Style.font.family
      font.pixelSize: Style.font.caption
      font.bold: true
    }
  }

  component Notice: Rectangle {
    id: noticeBox
    property string title
    property string subtitle
    property color tone: Commons.Color.warning
    property string actionText   // "" hides the button
    property bool actionHasCursor: false
    signal action()
    signal actionHovered()
    width: parent ? parent.width : 0
    implicitHeight: noticeColumn.implicitHeight + 2 * Style.space(10)
    radius: Style.cornerRadius
    color: Qt.rgba(tone.r, tone.g, tone.b, 0.08)
    border.width: 1
    border.color: tone

    // text first, action on its own row: long or translated text never
    // runs under the button
    ColumnLayout {
      id: noticeColumn
      anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: Style.space(10) }
      spacing: Style.space(2)
      Text {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
        text: noticeBox.title
        color: noticeBox.tone
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        font.bold: true
      }
      Text {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
        text: noticeBox.subtitle
        // facts (installed version, what to do) use the text color, not muted
        color: Commons.Color.foreground
        opacity: 0.75
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
      }
      // Omarchy's button, tinted by the banner's tone
      Button {
        Layout.topMargin: Style.space(6)
        visible: noticeBox.actionText !== ""
        text: noticeBox.actionText
        accent: noticeBox.tone
        bordered: true
        active: true
        hasCursor: noticeBox.actionHasCursor
        onHovered: function(on) { if (on) noticeBox.actionHovered() }
        onClicked: noticeBox.action()
      }
    }
  }

  component DeviceCard: Rectangle {
    id: card
    property string status: "off"   // ok | warn | off
    property string title
    property string subtitle
    property string badge           // "" hides it
    property color badgeTone: Commons.Color.muted
    default property alias extra: extraColumn.data
    width: parent ? parent.width : 0
    implicitHeight: cardBody.implicitHeight + 2 * Style.space(10)
    radius: Style.cornerRadius
    color: "transparent"
    border.width: 1
    border.color: Qt.rgba(Commons.Color.foreground.r, Commons.Color.foreground.g,
                          Commons.Color.foreground.b, status === "off" ? 0.08 : 0.18)

    ColumnLayout {
      id: cardBody
      anchors { left: parent.left; right: parent.right; top: parent.top; margins: Style.space(10) }
      spacing: Style.space(8)

      RowLayout {
        Layout.fillWidth: true
        spacing: Style.space(10)
        StatusDot {
          status: card.status
          Layout.alignment: Qt.AlignTop
          Layout.topMargin: Style.space(4)
        }
        ColumnLayout {
          Layout.fillWidth: true
          spacing: Style.space(2)
          Text {
            Layout.fillWidth: true
            elide: Text.ElideRight
            textFormat: Text.PlainText
            text: card.title
            color: Commons.Color.foreground
            opacity: card.status === "off" ? 0.6 : 1
            font.family: Style.font.family
            font.pixelSize: Style.font.body
            font.bold: true
          }
          Text {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            text: card.subtitle
            color: card.status === "warn" ? Commons.Color.warning : Commons.Color.foreground
            opacity: card.status === "warn" ? 1 : 0.75
            font.family: Style.font.family
            font.pixelSize: Style.font.caption
          }
        }
        Badge {
          visible: card.badge !== ""
          text: card.badge
          tone: card.badgeTone
          Layout.alignment: Qt.AlignTop
        }
      }

      ColumnLayout {
        id: extraColumn
        Layout.fillWidth: true
        // hidden when no extra row shows, so the card has no trailing gap
        visible: {
          for (let i = 0; i < children.length; ++i)
            if (children[i].visible) return true
          return false
        }
        spacing: Style.space(4)
      }
    }
  }

  component BatteryRow: RowLayout {
    id: battery
    property int percent: 0
    property string label
    property string status       // e.g. "charging", shown after the percentage
    property bool charging: false
    readonly property color tone: charging ? Commons.Color.accent
      : percent < 10 ? Commons.Color.urgent
      : percent < 20 ? Commons.Color.warning : Commons.Color.accent
    Layout.fillWidth: true
    spacing: Style.space(10)
    Text {
      textFormat: Text.PlainText
      text: battery.label
      color: Commons.Color.foreground
      opacity: 0.75
      font.family: Style.font.family
      font.pixelSize: Style.font.caption
    }
    Rectangle {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      implicitHeight: Style.space(5)
      radius: Math.min(height / 2, Style.cornerRadius)
      color: Qt.rgba(Commons.Color.foreground.r, Commons.Color.foreground.g, Commons.Color.foreground.b, 0.12)
      Rectangle {
        width: parent.width * Math.max(0, Math.min(100, battery.percent)) / 100
        height: parent.height
        radius: parent.radius
        color: battery.tone
      }
    }
    Text {
      textFormat: Text.PlainText
      text: battery.percent + "%" + (battery.status !== "" ? " · " + battery.status : "")
      color: Commons.Color.foreground
      font.family: Style.font.family
      font.pixelSize: Style.font.caption
      font.bold: true
    }
  }

  // ---- panel ----
  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent
    contentWidth: panel.fittedContentWidth(Style.space(380))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Style.space(560))

    content: PanelKeyCatcher {
      implicitHeight: contentColumn.implicitHeight
      anchors.fill: parent
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      // the first key shows the cursor where it is; later keys move it
      onMoveRequested: function(dx, dy) {
        if (!root.cursorActive) { root.cursorActive = true; return }
        root.moveCursor(dx + dy)
      }
      onActivateRequested: if (root.cursorActive) root.activateCursor()
      onTextKey: function(text) { if (text === "r" || text === "R") root.refresh() }

      Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: width
        contentHeight: contentColumn.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.VerticalFlick
        interactive: contentHeight > height
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
          id: contentColumn
          width: flick.width
          spacing: Style.space(12)

          PanelHero {
            title: strings.t("panel.title")
            meta: root.tr("panel.connected", root.devices.length)
                  + (root.lastProbe ? " · " + root.tr("panel.checked", root.lastProbe) : "")
            iconComponent: Component {
              // neutral: the bar bolt and the banner already carry the alert
              AtkMark { width: Style.font.display; height: Style.font.display }
            }
          }

          Notice {
            visible: root.notice !== ""
            title: root.noticeTitle()
            subtitle: root.noticeSubtitle()
            tone: root.noticeIsError ? Commons.Color.urgent : Commons.Color.warning
            actionText: root.noticeAction === "update" ? strings.t("btn.updateInHub")
              : root.noticeAction === "setup" ? strings.t("btn.setUpAccess") : ""
            actionHasCursor: root.cursorActive && root.cursorKey === root.noticeAction
            onActionHovered: root.setCursor(root.noticeAction)
            onAction: root.activate(root.noticeAction)
          }

          Text {
            width: parent.width
            visible: root.devices.length === 0
            textFormat: Text.PlainText
            text: strings.t("panel.empty")
            color: Commons.Color.foreground
            opacity: 0.75
            font.family: Style.font.family
            font.pixelSize: Style.font.caption
          }

          Repeater {
            model: root.devices
            DeviceCard {
              id: deviceCard
              required property var modelData
              status: root.deviceStatus(modelData)
              title: modelData.name
              subtitle: root.deviceSubtitle(modelData)
              badge: root.firmwareBadge(modelData)
              badgeTone: root.firmwareTone(modelData)

              BatteryRow {
                visible: deviceCard.modelData.battery >= 0
                percent: deviceCard.modelData.battery
                charging: deviceCard.modelData.charging === true
                status: charging ? strings.t("receiver.charging") : ""
                label: strings.t("receiver.battery")
              }
            }
          }

          PanelSeparator {}

          RowLayout {
            width: parent.width
            spacing: Style.space(8)
            Button {
              text: strings.t("btn.openHub")
              bordered: true
              hasCursor: root.cursorActive && root.cursorKey === "openHub"
              onHovered: function(on) { if (on) root.setCursor("openHub") }
              onClicked: root.openHub()
            }
            Item { Layout.fillWidth: true }
            Button {
              text: strings.t("btn.recheck")
              bordered: true
              hasCursor: root.cursorActive && root.cursorKey === "recheck"
              onHovered: function(on) { if (on) root.setCursor("recheck") }
              onClicked: root.refresh()
            }
          }
        }
      }
    }
  }
}
