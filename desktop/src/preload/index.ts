import { contextBridge, ipcRenderer, type IpcRendererEvent } from 'electron'
import { electronAPI } from '@electron-toolkit/preload'

import { BACKEND_IPC, type BackendStatus } from '../shared/backend'
import { DIALOG_IPC } from '../shared/dialog'

// Narrow, typed bridge to the main process - the renderer gets no direct
// access to ipcRenderer channels except these.
const api = {
  backend: {
    getStatus: (): Promise<BackendStatus> => ipcRenderer.invoke(BACKEND_IPC.getStatus),
    restart: (): Promise<void> => ipcRenderer.invoke(BACKEND_IPC.restart),
    onStatus: (listener: (status: BackendStatus) => void): (() => void) => {
      const handler = (_event: IpcRendererEvent, status: BackendStatus): void => listener(status)
      ipcRenderer.on(BACKEND_IPC.status, handler)
      return () => ipcRenderer.removeListener(BACKEND_IPC.status, handler)
    }
  },
  dialog: {
    /** Native folder selection - null if cancelled. */
    pickFolder: (title: string, defaultPath?: string): Promise<string | null> =>
      ipcRenderer.invoke(DIALOG_IPC.pickFolder, title, defaultPath)
  }
}

export type DesktopApi = typeof api

if (process.contextIsolated) {
  try {
    contextBridge.exposeInMainWorld('electron', electronAPI)
    contextBridge.exposeInMainWorld('api', api)
  } catch (error) {
    console.error(error)
  }
} else {
  // @ts-ignore (define in dts)
  window.electron = electronAPI
  // @ts-ignore (define in dts)
  window.api = api
}
