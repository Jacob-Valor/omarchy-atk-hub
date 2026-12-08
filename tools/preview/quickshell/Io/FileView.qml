import QtQuick
import Preview
QtObject {
  id: f
  property string path
  property bool watchChanges
  property bool printErrors: true
  property bool preload: true
  property bool blockAllReads
  property bool blockLoading
  property bool blockWrites
  property bool atomicWrites
  signal loaded()
  signal loadFailed(int error)
  signal fileChanged()
  signal saved()
  property string _text: ""
  property bool _read_once: false
  // like blockAllReads: the first text() call reads synchronously
  function text() { if (_read_once || !path) return _text; const r = Bridge.read(path); return r === null || r === undefined ? "" : r }
  function data() { return _text }
  function reload() { _read() }
  function setText(t) {}
  function _read() {
    _read_once = true
    const r = path ? Bridge.read(path) : null
    if (r === null || r === undefined) { _text = ""; loadFailed(1) } else { _text = r; loaded() }
  }
  onPathChanged: if (preload) Qt.callLater(_read)
  Component.onCompleted: if (preload && path) _read()
}
