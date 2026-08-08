(async function() {
var id = PLUGIN_ID;

window.debug = {
  reloadPlugin: async function(pid) {
    pid = pid || id
    try { await app.plugins.disablePlugin(pid); await app.plugins.enablePlugin(pid); return "ok" }
    catch (e) { return "error: " + e.message }
  },

  execCommand: async function(id) {
    var cmd = app.commands.commands[id]
    if (!cmd) {
      var matches = Object.values(app.commands.commands).filter(function(c) {
        return c.id.indexOf(id) >= 0 || c.name.indexOf(id) >= 0
      })
      return matches.length ? matches.map(function(c) { return c.id }) : null
    }
    try { await cmd.callback(); return "ok" } catch (e) { return "error: " + e.message }
  },

  listCommands: function(filter) {
    if (!filter) filter = ""
    return Object.values(app.commands.commands).filter(function(c) {
      return c.id.indexOf(filter) >= 0
    }).map(function(c) { return c.id })
  }
};

for (var i = 0; i < 40; i++) { if (window.app) break; await new Promise(function(r) { setTimeout(r, 200) }) }
if (!window.app) return "error: app not available"

for (var i = 0; i < 20; i++) {
  var btns = document.querySelectorAll("button")
  var clicked = false
  for (var j = 0; j < btns.length; j++) {
    var txt = btns[j].textContent.toLowerCase()
    if (txt.indexOf("信任") >= 0 || txt.indexOf("turn off") >= 0 || txt.indexOf("enable community") >= 0 || txt.indexOf("trust") >= 0) {
      btns[j].click(); clicked = true; break
    }
  }
  if (clicked) break
  await new Promise(function(r) { setTimeout(r, 200) })
}

for (var i = 0; i < 40; i++) { if (window.app) break; await new Promise(function(r) { setTimeout(r, 200) }) }
if (!window.app) return "error: app unavailable after trust"

for (var i = 0; i < 30; i++) {
  if (document.querySelector(".modal-container")) break
  await new Promise(function(r) { setTimeout(r, 200) })
}
if (app.setting && typeof app.setting.close === "function") {
  try { app.setting.close() } catch(e) {}
}

if (app.plugins && app.plugins.plugins && app.plugins.plugins[id]) return "ok"
try {
  if (app.plugins.loadManifests) await app.plugins.loadManifests();
  await app.plugins.enablePlugin(id);
} catch (e) { return "error: enablePlugin threw - " + e.message }
if (!app.plugins.plugins[id]) return "error: enablePlugin returned but plugin not in list"

await new Promise(function(r) { setTimeout(r, 500) })
var notices = document.querySelector(".notice-container")
if (notices && notices.textContent.indexOf("Plugin failure") >= 0) {
  var msg = document.querySelector(".notice")
  return "error: plugin load failed - " + (msg ? msg.textContent : "unknown")
}
return "ok"
})()
