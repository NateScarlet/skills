(async()=>{
  try{await app.plugins.disablePlugin(PLUGIN_ID);await app.plugins.enablePlugin(PLUGIN_ID);return'ok'}
  catch(e){return'error: '+e.message}
})()
