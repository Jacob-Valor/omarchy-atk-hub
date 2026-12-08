import QtQuick
import Preview
QtObject {
  id: p
  property var command: []
  property var environment: ({})
  property bool clearEnvironment
  property string workingDirectory
  property bool running: false
  property QtObject stdout: null
  property QtObject stderr: null
  signal started()
  signal exited(int exitCode, int exitStatus)
  function exec(cmd) { command = cmd; running = true }
  function signal(sig) {}
  onRunningChanged: if (running) Qt.callLater(function() {
    const r = Bridge.run(p.command)
    if (p.stdout) { p.stdout.text = r.stdout; if (p.stdout.streamFinished) p.stdout.streamFinished() }
    p.running = false
    p.exited(r.code, 0)
  })
}
