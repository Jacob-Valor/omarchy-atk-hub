import QtQuick
import qs.Commons
import qs.Commons as Commons
// Preview stand-in for qs.Ui.KeyboardPanel (a Wayland layer-shell popup).
// Same public API; drawn as Omarchy's popup card under the anchor.
Item {
  id: root
  property Item anchorItem
  property var owner: null
  property var bar: null
  property bool open: false
  property Item focusTarget: null
  property int padding: Style.spacing.popupPadding
  property int contentWidth: Style.space(280)
  property int contentHeight: Style.space(200)
  property var borderSpec: Border.surfaceSpec("popups", "border", Commons.Color.popups.border, Math.max(1, Style.space(2)))
  property Component content: null
  readonly property Item loadedContent: contentLoader.item
  readonly property real loadedContentHeight: contentLoader.item ? contentLoader.item.implicitHeight : 0
  function fittedContentWidth(width, cap) { return cap !== undefined ? Math.min(width, cap) : width }
  function fittedContentHeight(implicitHeight, cap) { return Math.max(0, Math.min(implicitHeight, cap !== undefined ? cap : implicitHeight)) }
  visible: open
  x: 0
  y: (anchorItem ? anchorItem.height : 30) + Style.gapsOut
  width: contentWidth + padding * 2 + Border.left(borderSpec) + Border.right(borderSpec)
  height: contentHeight + padding * 2 + Border.top(borderSpec) + Border.bottom(borderSpec)
  BorderSurface {
    anchors.fill: parent
    color: Commons.Color.popups.background
    borderSpec: root.borderSpec
    radius: Style.cornerRadius
  }
  Loader {
    id: contentLoader
    x: root.padding + Border.left(root.borderSpec)
    y: root.padding + Border.top(root.borderSpec)
    width: root.contentWidth
    height: root.contentHeight
    sourceComponent: root.content
  }
}
