import QtQuick
import qs.Commons as Commons

// The ATK mark: the hub's lightning bolt, drawn with the exact path data from
// the official ATK HUB logo (docs/atk-logo.svg, viewBox 0 0 32 32, #FF6900). Color follows the
// bar's foreground (or alertColor when the widget is active) so the mark
// rides the theme; the logo's own orange is the fallback ink.
Item {
  id: root

  property bool active: false
  property color foreground: Commons.Color.foreground
  property color alertColor: Commons.Color.urgent
  property color fallbackInk: "#FF6900"

  // The glyph's own aspect is 1:1 on a 32-grid; the bar icon canvas is square.
  width: 32
  height: 32

  Canvas {
    id: mark
    anchors.fill: parent
    antialiasing: true

    readonly property color ink: Commons.Color.foreground.a > 0
      ? (root.active ? root.alertColor : root.foreground)
      : root.fallbackInk

    onPaint: {
      const ctx = getContext("2d")
      ctx.reset()
      ctx.fillStyle = ink

      // Left sail — from the official path (mirror of the right one).
      ctx.beginPath()
      // M16.248 11.628
      ctx.moveTo(16.248, 11.628)
      // c.895.61 4.1 2.043 12.026-1.054
      ctx.bezierCurveTo(17.143, 12.238, 20.348, 13.671, 28.274, 10.574)
      // .222-.085.398.222.213.38
      ctx.bezierCurveTo(28.496, 10.489, 28.672, 10.796, 28.487, 10.954)
      // -2.97 2.487-10.833 9.743-16.2 20.92
      ctx.bezierCurveTo(25.517, 13.441, 17.654, 20.697, 12.287, 31.874)
      // -.117.239-.456.103-.383-.155
      ctx.bezierCurveTo(12.17, 32.113, 11.831, 31.977, 11.904, 31.719)
      // 1.225-4.426 3.48-13.255 4.041-19.928
      ctx.bezierCurveTo(13.129, 27.293, 15.384, 18.464, 15.945, 11.791)
      // .014-.163.181-.254.312-.163z
      ctx.bezierCurveTo(15.959, 11.628, 16.126, 11.537, 16.248, 11.628)
      ctx.closePath()
      ctx.fill()

      // Right sail — the second subpath of the same official path.
      ctx.beginPath()
      ctx.moveTo(12.315, 20.372)
      ctx.bezierCurveTo(11.42, 19.762, 8.215, 18.328, 0.289, 21.425)
      ctx.bezierCurveTo(0.067, 21.511, -0.109, 21.204, 0.077, 21.045)
      ctx.bezierCurveTo(3.047, 18.564, 10.914, 11.304, 16.28, 0.128)
      ctx.bezierCurveTo(16.397, -0.112, 16.737, 0.024, 16.664, 0.281)
      ctx.bezierCurveTo(15.439, 4.707, 13.184, 13.537, 12.622, 20.211)
      ctx.bezierCurveTo(12.609, 20.373, 12.442, 20.463, 12.315, 20.372)
      ctx.closePath()
      ctx.fill()
    }

    // ink folds in theme colors and the active (update) state
    onInkChanged: mark.requestPaint()
    onWidthChanged: mark.requestPaint()
    onHeightChanged: mark.requestPaint()
  }
}
