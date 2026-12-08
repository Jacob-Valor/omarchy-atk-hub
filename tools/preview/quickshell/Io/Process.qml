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
  // Runs synchronously through the bridge, then feeds stdout to whichever
  // reader is attached: SplitParser (line by line) or StdioCollector (all).
  onRunningChanged: if (running) Qt.callLater(function() {
    const r = Bridge.run(p.command)
    if (p.stdout && "splitMarker" in p.stdout) {
      const lines = r.stdout.split("\n")
      for (let i = 0; i < lines.length; i++) if (lines[i] !== "") p.stdout.read(lines[i])
    } else if (p.stdout) {
      p.stdout.text = r.stdout
      p.stdout.streamFinished()
    }
    p.running = false
    p.exited(r.code, 0)
  })
}
