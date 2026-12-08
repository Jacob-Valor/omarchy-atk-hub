import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "."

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

  // ---- device state (fed by the probe process) ----
  property bool probeOk: true
  property string access: "ok"   // ok | denied
  property var devices: []       // one entry per connected device, see atk-hub-probe
  property string lastProbe: ""
  property bool probePending: false

  // The probe ships inside the plugin directory, next to this file.
  readonly property string probePath:
    decodeURIComponent(Qt.resolvedUrl("atk-hub-probe").toString().replace(/^file:\/\//, ""))

  readonly property var flashing: devices.find(d => d.state === "bootloader")
  readonly property var outdated: devices.find(d => d.mouseUpdate)

  // One banner at most, most urgent first.
  readonly property string notice:
    !probeOk ? "probeFailed"
    : access === "denied" ? "denied"
    : flashing ? "flashing"
    : outdated ? "mouseUpdate"
    : ""
  readonly property bool noticeIsError: notice === "probeFailed" || notice === "denied"

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function refresh() {
    if (probeProc.running) { probePending = true; return }
    probeProc.running = true
  }

  // strings.t() with one %1 filled in. Until the catalog has loaded, t()
  // returns the bare key; .arg() on that would warn, so it is left as is.
  function tr(key, value) {
    const s = strings.t(key)
    return s.indexOf("%1") >= 0 ? s.arg(value) : s
  }

  function openHub() {
    if (root.bar) root.bar.run("xdg-open https://hub.atk.pro/")
  }

  function openHubFirmware() {
    if (root.bar) root.bar.run("xdg-open https://hub.atk.pro/?tab=firmware")
  }

  function noticeTitle() {
    switch (notice) {
    case "probeFailed": return strings.t("notice.probeFailed")
    case "denied": return strings.t("notice.denied")
    case "flashing": return tr("notice.flashing", flashing.name)
    case "mouseUpdate": return tr("notice.mouseUpdate", outdated.mouseLatestFw)
    }
    return ""
  }

  function noticeSubtitle() {
    switch (notice) {
    case "probeFailed": return strings.t("notice.probeFailedSub")
    case "denied": return strings.t("notice.deniedSub")
    case "flashing": return strings.t("notice.flashingSub")
    case "mouseUpdate": return tr("notice.mouseUpdateSub", outdated.mouseFw)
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
    const line = parts.join(" · ")
    // the hint gets its own line so it never wraps mid-phrase
    return d.mouseState === "asleep" ? line + "\n" + strings.t("receiver.mouseAsleep") : line
  }

  ShellIpc {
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
        try {
          const s = JSON.parse(text.trim())
          root.access = s.access
          root.devices = s.devices
          root.probeOk = true
        } catch (e) {
          console.warn("jacob.atk-hub: unreadable probe output:", e)
          root.probeOk = false
        }
        root.lastProbe = Qt.formatTime(new Date(), "HH:mm:ss")
        if (root.probePending) { root.probePending = false; Qt.callLater(root.refresh) }
      }
    }
  }

  Timer {
    interval: 15000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  // ---- bar icon ----
  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    tooltipText: strings.t("tooltip")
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
    signal action()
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
    readonly property color tone: percent < 10 ? Commons.Color.urgent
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
      text: battery.percent + "%"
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
            actionText: root.notice === "mouseUpdate" ? strings.t("btn.updateInHub") : ""
            onAction: root.openHubFirmware()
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
              badge: modelData.mouseFw !== ""
                     ? modelData.mouseFw + (modelData.mouseUpdate ? " ⬆" : " ✓") : ""
              badgeTone: modelData.mouseUpdate ? Commons.Color.warning : Commons.Color.accent

              BatteryRow {
                visible: deviceCard.modelData.battery >= 0
                percent: deviceCard.modelData.battery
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
              onClicked: root.openHub()
            }
            Item { Layout.fillWidth: true }
            Button {
              text: strings.t("btn.recheck")
              bordered: true
              onClicked: root.refresh()
            }
          }
        }
      }
    }
  }
}
