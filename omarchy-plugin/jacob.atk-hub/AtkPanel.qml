import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "."

Panel {
  id: root
  moduleName: "jacob.atk-hub"
  ipcTarget: "jacob.atk-hub"

  // ---- device state (fed by the probe process) ----
  property bool probeOk: true
  property string access: "ok"   // ok | denied
  property var devices: []       // one entry per connected device, see atk-hub-probe
  property string lastProbe: ""
  property bool probePending: false
  property real contentImplicitHeight: 0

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
    case "flashing": return strings.t("notice.flashing").arg(flashing.name)
    case "mouseUpdate": return strings.t("notice.mouseUpdate").arg(outdated.mouseLatestFw)
    }
    return ""
  }

  function noticeSubtitle() {
    switch (notice) {
    case "probeFailed": return strings.t("notice.probeFailedSub")
    case "denied": return strings.t("notice.deniedSub")
    case "flashing": return strings.t("notice.flashingSub")
    case "mouseUpdate": return strings.t("notice.mouseUpdateSub").arg(outdated.mouseFw)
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
    if (d.receiverFw !== "") parts.push(strings.t("receiver.firmware").arg(d.receiverFw))
    const line = parts.join(" · ")
    // the hint gets its own line so it never wraps mid-phrase
    return d.mouseState === "asleep" ? line + "\n" + strings.t("receiver.mouseAsleep") : line
  }

  ShellIpc {
    target: "jacob.atk-hub"
    function open(): void { root.open() }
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
    iconComponent: atkMarkComponent
    tooltipText: strings.t("tooltip")
    onPressed: function(b) {
      if (b === Qt.RightButton) root.openHub()
      else root.toggle()
    }
  }

  Component {
    id: atkMarkComponent
    AtkMark {
      active: root.notice !== ""
      // same severity as the banner: warning for updates, urgent for errors
      alertColor: root.noticeIsError ? Commons.Color.urgent : Commons.Color.warning
    }
  }

  // ---- building blocks ----

  // filled = live, hollow = asleep / absent
  component StatusDot: Rectangle {
    id: dot
    property string status: "off"   // ok | warn | off
    readonly property color tone: status === "ok" ? Commons.Color.success
      : status === "warn" ? Commons.Color.warning : Commons.Color.muted
    implicitWidth: Style.space(10)
    implicitHeight: Style.space(10)
    radius: width / 2
    color: status === "off" ? "transparent" : tone
    border.width: status === "off" ? 1.5 : 0
    border.color: tone
  }

  // pill sized to its text
  component Badge: Rectangle {
    id: badge
    property alias text: badgeLabel.text
    property color tone: Commons.Color.muted
    implicitWidth: badgeLabel.implicitWidth + 2 * Style.space(10)
    implicitHeight: badgeLabel.implicitHeight + 2 * Style.space(3)
    radius: height / 2
    color: "transparent"
    border.width: 1
    border.color: badge.tone
    Text {
      id: badgeLabel
      anchors.centerIn: parent
      textFormat: Text.PlainText
      color: badge.tone
      font.pixelSize: Style.font.caption
    }
  }

  // Panel button. tone tints the fill and border; the label always uses the
  // text color so it stays readable on any theme. Hover, press and keyboard
  // focus each change it visibly.
  component ToneButton: Button {
    id: toneButton
    property color tone: Commons.Color.warning
    property real borderAlpha: 1
    leftPadding: Style.space(14)
    rightPadding: Style.space(14)
    topPadding: Style.space(7)
    bottomPadding: Style.space(7)
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    contentItem: Text {
      text: toneButton.text
      textFormat: Text.PlainText
      color: Commons.Color.foreground
      font.pixelSize: Style.font.caption
      font.bold: true
      horizontalAlignment: Text.AlignHCenter
      verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle {
      radius: Style.space(8)
      color: Qt.rgba(toneButton.tone.r, toneButton.tone.g, toneButton.tone.b,
                     toneButton.down ? 0.32 : toneButton.hovered ? 0.22 : 0.14)
      border.width: toneButton.visualFocus ? 2 : 1
      border.color: Qt.rgba(toneButton.tone.r, toneButton.tone.g, toneButton.tone.b,
                            toneButton.visualFocus ? 1 : toneButton.borderAlpha)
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
    radius: Style.space(10)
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
        font.pixelSize: Style.font.caption
      }
      ToneButton {
        Layout.topMargin: Style.space(6)
        visible: noticeBox.actionText !== ""
        text: noticeBox.actionText
        tone: noticeBox.tone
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
    implicitHeight: cardBody.implicitHeight + 2 * Style.space(12)
    radius: Style.space(10)
    color: "transparent"
    border.width: 1
    border.color: Qt.rgba(Commons.Color.foreground.r, Commons.Color.foreground.g,
                          Commons.Color.foreground.b, status === "off" ? 0.08 : 0.18)

    ColumnLayout {
      id: cardBody
      anchors { left: parent.left; right: parent.right; top: parent.top; margins: Style.space(12) }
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
            font.pixelSize: Style.font.body
          }
          Text {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            text: card.subtitle
            color: card.status === "warn" ? Commons.Color.warning : Commons.Color.foreground
            opacity: card.status === "warn" ? 1 : 0.75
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
      : percent < 20 ? Commons.Color.warning : Commons.Color.success
    Layout.fillWidth: true
    spacing: Style.space(10)
    Text {
      textFormat: Text.PlainText
      text: battery.label
      color: Commons.Color.foreground
      opacity: 0.75
      font.pixelSize: Style.font.caption
    }
    Rectangle {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      implicitHeight: Style.space(6)
      radius: height / 2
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
      font.pixelSize: Style.font.caption
    }
  }

  // ---- panel content ----
  Component {
    id: contentComponent
    ScrollView {
      id: scrollArea
      anchors.fill: parent
      clip: true
      ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
      ScrollBar.vertical.policy: ScrollBar.AsNeeded

      Column {
        id: contentColumn
        width: scrollArea.availableWidth
        spacing: Style.space(12)

        // The panel sizes itself from this column; content delegates are
        // instantiated late, so the height is pushed up instead of read down.
        onImplicitHeightChanged: root.contentImplicitHeight = implicitHeight
        Component.onCompleted: root.contentImplicitHeight = implicitHeight

        PanelHero {
          width: parent.width
          title: strings.t("panel.title")
          meta: strings.t("panel.connected").arg(root.devices.length)
                + (root.lastProbe ? " · " + strings.t("panel.checked").arg(root.lastProbe) : "")
          iconComponent: heroMarkComponent
        }

        Component {
          id: heroMarkComponent
          // neutral: the bar bolt and the banner already carry the alert
          AtkMark { width: 40; height: 40 }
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
            badgeTone: modelData.mouseUpdate ? Commons.Color.warning : Commons.Color.success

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
          ToneButton {
            text: strings.t("btn.openHub")
            tone: Commons.Color.foreground
            borderAlpha: 0.3
            onClicked: root.openHub()
          }
          Item { Layout.fillWidth: true }
          ToneButton {
            text: strings.t("btn.recheck")
            tone: Commons.Color.foreground
            borderAlpha: 0.3
            onClicked: root.refresh()
          }
        }
      }
    }
  }

  // ---- panel ----
  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    contentWidth: panel.fittedContentWidth(Style.space(420))
    contentHeight: panel.fittedContentHeight(root.contentImplicitHeight, Style.space(560))
    content: contentComponent
  }
}
