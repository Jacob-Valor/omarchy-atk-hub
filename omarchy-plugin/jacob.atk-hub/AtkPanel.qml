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
  property string access: "ok"               // ok | denied
  property string keyboardState: "missing"   // connected | bootloader | missing
  property string keyboardName: ""
  property string dongleState: "missing"     // present | missing
  property string mouseState: "asleep"       // awake | asleep
  property string mouseFw: ""                // "" = not readable
  property string mouseLatestFw: ""
  property string dongleFw: ""
  property int mouseBattery: -1              // -1 = not readable
  property bool mouseUpdate: false
  property string lastProbe: ""
  property bool probePending: false
  property real contentImplicitHeight: 0

  // The probe ships inside the plugin directory, next to this file.
  readonly property string probePath:
    decodeURIComponent(Qt.resolvedUrl("atk-hub-probe").toString().replace(/^file:\/\//, ""))

  readonly property int deviceCount:
    (keyboardState !== "missing" ? 1 : 0) + (mouseState === "awake" ? 1 : 0)

  // One banner at most, most urgent first.
  readonly property string notice:
    !probeOk ? "probeFailed"
    : access === "denied" ? "denied"
    : keyboardState === "bootloader" ? "flashing"
    : mouseUpdate ? "mouseUpdate"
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
    case "flashing": return strings.t("notice.flashing")
    case "mouseUpdate": return strings.t("notice.mouseUpdate").arg(mouseLatestFw)
    }
    return ""
  }

  function noticeSubtitle() {
    switch (notice) {
    case "probeFailed": return strings.t("notice.probeFailedSub")
    case "denied": return strings.t("notice.deniedSub")
    case "flashing": return strings.t("notice.flashingSub")
    case "mouseUpdate": return strings.t("notice.mouseUpdateSub").arg(mouseFw)
    }
    return ""
  }

  function keyboardSubtitle() {
    if (keyboardState === "connected") return strings.t("kb.wired")
    if (keyboardState === "bootloader") return strings.t("kb.bootloader")
    return strings.t("kb.missing")
  }

  function mouseSubtitle() {
    if (dongleState !== "present") return strings.t("mouse.noReceiver")
    const receiver = dongleFw !== "" ? " · " + strings.t("mouse.receiver").arg(dongleFw) : ""
    return (mouseState === "awake" ? strings.t("mouse.link") : strings.t("mouse.asleep")) + receiver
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
          root.keyboardState = s.keyboardState
          root.keyboardName = s.keyboardName
          root.dongleState = s.dongleState
          root.mouseState = s.mouseState
          root.mouseFw = s.mouseFw
          root.mouseLatestFw = s.mouseLatestFw
          root.dongleFw = s.dongleFw
          root.mouseBattery = s.mouseBattery
          root.mouseUpdate = s.mouseUpdate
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
    AtkMark { active: root.notice !== "" }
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

  component Notice: Rectangle {
    id: noticeBox
    property string title
    property string subtitle
    property color tone: Commons.Color.warning
    property string actionText   // "" hides the button
    signal action()
    width: parent ? parent.width : 0
    implicitHeight: noticeRow.implicitHeight + 2 * Style.space(12)
    radius: Style.space(10)
    color: Qt.rgba(tone.r, tone.g, tone.b, 0.08)
    border.width: 1
    border.color: tone

    RowLayout {
      id: noticeRow
      anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: Style.space(12) }
      spacing: Style.space(10)
      ColumnLayout {
        Layout.fillWidth: true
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
          color: Commons.Color.muted
          font.pixelSize: Style.font.caption
        }
      }
      Button {
        visible: noticeBox.actionText !== ""
        text: noticeBox.actionText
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
            color: card.status === "off" ? Commons.Color.muted : Commons.Color.foreground
            font.pixelSize: Style.font.body
          }
          Text {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            text: card.subtitle
            color: card.status === "warn" ? Commons.Color.warning : Commons.Color.muted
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
      color: Commons.Color.muted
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
          meta: strings.t("panel.connected").arg(root.deviceCount)
                + (root.lastProbe ? " · " + strings.t("panel.checked").arg(root.lastProbe) : "")
          iconComponent: heroMarkComponent
        }

        Component {
          id: heroMarkComponent
          AtkMark { width: 40; height: 40; active: root.notice !== "" }
        }

        Notice {
          visible: root.notice !== ""
          title: root.noticeTitle()
          subtitle: root.noticeSubtitle()
          tone: root.noticeIsError ? Commons.Color.urgent : Commons.Color.warning
          actionText: root.notice === "mouseUpdate" ? strings.t("btn.updateInHub") : ""
          onAction: root.openHubFirmware()
        }

        DeviceCard {
          status: root.keyboardState === "connected" ? "ok"
                : root.keyboardState === "bootloader" ? "warn" : "off"
          title: root.keyboardName !== "" ? root.keyboardName : strings.t("kb.default")
          subtitle: root.keyboardSubtitle()
        }

        DeviceCard {
          status: root.mouseState === "awake" ? "ok" : "off"
          title: strings.t("mouse.default")
          subtitle: root.mouseSubtitle()
          badge: root.mouseState === "awake" && root.mouseFw !== ""
                 ? root.mouseFw + (root.mouseUpdate ? " ⬆" : " ✓") : ""
          badgeTone: root.mouseUpdate ? Commons.Color.warning : Commons.Color.success

          BatteryRow {
            visible: root.mouseState === "awake" && root.mouseBattery >= 0
            percent: root.mouseBattery
            label: strings.t("mouse.battery")
          }
        }

        PanelSeparator {}

        RowLayout {
          width: parent.width
          spacing: Style.space(8)
          Button {
            text: strings.t("btn.openHub")
            onClicked: root.openHub()
          }
          Item { Layout.fillWidth: true }
          Button {
            text: strings.t("btn.recheck")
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
