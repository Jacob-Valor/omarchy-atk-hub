.pragma library

// State shared by every copy of the widget: Omarchy builds one per bar, so one
// per monitor. One copy, the leader, runs the probe, the hotplug watcher and
// the notifications; every copy shows the same state. When the leader goes
// (its monitor is unplugged), the next copy takes over.

var panels = []
var openPanels = []
var leader = null
var state = { probeOk: true, access: "ok", accessSetUp: true, devices: [], lastProbe: "" }
// device id -> lowest battery threshold already notified for the current drop
var warned = ({})

function register(panel) {
  if (panels.indexOf(panel) < 0) panels.push(panel)
  if (!leader) setLeader(panel)
  panel.syncFromStore(state)
  syncOpen()
}

function unregister(panel) {
  panels = panels.filter(function(p) { return p !== panel })
  openPanels = openPanels.filter(function(p) { return p !== panel })
  if (leader === panel) setLeader(panels.length > 0 ? panels[0] : null)
  syncOpen()
}

function setLeader(panel) {
  leader = panel
  for (var i = 0; i < panels.length; i++) panels[i].leading = panels[i] === leader
  if (leader) leader.leading = true
}

function publish(next) {
  state = next
  for (var i = 0; i < panels.length; i++) panels[i].syncFromStore(state)
}

function setOpen(panel, open) {
  openPanels = openPanels.filter(function(p) { return p !== panel })
  if (open) openPanels.push(panel)
  syncOpen()
}

function syncOpen() {
  var any = openPanels.length > 0
  for (var i = 0; i < panels.length; i++) panels[i].anyPanelOpen = any
}

function requestRefresh() {
  if (leader) leader.refresh()
}

// Devices whose battery just crossed a threshold (once per drop). thresholds
// ascending, e.g. [10, 20]. A charging mouse is not warned about. A device
// that recovers 5 points above the highest threshold (charged) arms the
// warnings again.
function batteryAlerts(devices, thresholds) {
  var alerts = []
  var highest = thresholds[thresholds.length - 1]
  for (var i = 0; i < devices.length; i++) {
    var d = devices[i]
    if (d.battery < 0 || d.charging) continue
    var level = null
    for (var t = 0; t < thresholds.length; t++) {
      if (d.battery <= thresholds[t]) { level = thresholds[t]; break }
    }
    if (level === null) {
      if (d.battery > highest + 5) delete warned[d.id]
      continue
    }
    if (warned[d.id] === undefined || level < warned[d.id]) {
      warned[d.id] = level
      alerts.push({ device: d, level: level })
    }
  }
  return alerts
}
