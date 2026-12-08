pragma Singleton
import QtQuick
import Preview
QtObject {
  function env(name) { return Bridge.env(name) }
  function execDetached(cmd) { Bridge.exec(cmd) }
}
