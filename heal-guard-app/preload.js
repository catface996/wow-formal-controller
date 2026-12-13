const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('guard', {
  status: () => ipcRenderer.invoke('guard:status'),
  start: (id, opts) => ipcRenderer.invoke('guard:start', id, opts),
  startAll: (opts) => ipcRenderer.invoke('guard:startAll', opts),
  stop: (id) => ipcRenderer.invoke('guard:stop', id),
  stopAll: () => ipcRenderer.invoke('guard:stopAll'),
  setPoll: (pollS, statusS) => ipcRenderer.invoke('poll:set', pollS, statusS),
  // kill(pid): that one process; kill({ pids }): the modules listed in the "kill all" dialog (never the old scripts)
  kill: (arg) => ipcRenderer.invoke('guard:kill', arg),
  processes: () => ipcRenderer.invoke('proc:list'),
  onProcChanged: (fn) => ipcRenderer.on('proc:changed', () => fn()),
  subscribe: () => ipcRenderer.invoke('log:subscribe'),
  saveConfig: (c) => ipcRenderer.invoke('config:save', c),
  openSightings: () => ipcRenderer.invoke('sightings:open'),
  openLongmove: () => ipcRenderer.invoke('longmove:open'),
  orcaSessions: () => ipcRenderer.invoke('orca:sessions'),
  orcaSimulate: (a) => ipcRenderer.invoke('orca:simulate', a),
  onLines: (fn) => ipcRenderer.on('log:lines', (_e, msg) => fn(msg)),
});
