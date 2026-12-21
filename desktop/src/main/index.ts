import { app, shell, BrowserWindow, dialog, ipcMain } from 'electron'
import { join, resolve } from 'path'
import { electronApp, optimizer, is } from '@electron-toolkit/utils'
import icon from '../../resources/icon.png?asset'

import { BACKEND_IPC } from '../shared/backend'
import { DIALOG_IPC } from '../shared/dialog'
import { BackendProcess } from './backend'

// project root = folder above desktop/ (backend/, data/, .venv/ live there)
const projectRoot = process.env.PS3EYE_ROOT ?? resolve(app.getAppPath(), '..')
const fakeCameras = process.argv.includes('--fake') || process.env.PS3EYE_FAKE === '1'
// installed app: the backend is a bundled program next to the app (electron-builder extraResources)
const bundledBackend = app.isPackaged ? join(process.resourcesPath, 'backend') : null
const backend = new BackendProcess(projectRoot, fakeCameras, bundledBackend)

// Only one window per mode: a second instance with real cameras would fight
// over them. Fake mode gets its own profile, so it can run next to the real app.
if (fakeCameras) app.setPath('userData', `${app.getPath('userData')}-fake`)
const isFirstInstance = app.requestSingleInstanceLock()
if (!isFirstInstance) app.quit()

function createWindow(): void {
  const mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 680,
    show: false,
    title: 'Head Tracker',
    backgroundColor: '#0d1117', // = --background, no white flash on start
    autoHideMenuBar: true,
    icon,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      sandbox: false
    }
  })

  mainWindow.on('ready-to-show', () => {
    mainWindow.show()
  })

  mainWindow.webContents.setWindowOpenHandler((details) => {
    shell.openExternal(details.url)
    return { action: 'deny' }
  })

  // pass the backend status on to this window
  const unsubscribe = backend.onStatus((status) => {
    if (!mainWindow.isDestroyed()) mainWindow.webContents.send(BACKEND_IPC.status, status)
  })
  mainWindow.on('closed', unsubscribe)

  // HMR for renderer base on electron-vite cli.
  // Load the remote URL for development or the local html file for production.
  if (is.dev && process.env['ELECTRON_RENDERER_URL']) {
    mainWindow.loadURL(process.env['ELECTRON_RENDERER_URL'])
  } else {
    mainWindow.loadFile(join(__dirname, '../renderer/index.html'))
  }
}

// a second start brings the running window to the front instead
app.on('second-instance', () => {
  const window = BrowserWindow.getAllWindows()[0]
  if (!window) return
  if (window.isMinimized()) window.restore()
  window.focus()
})

app.whenReady().then(() => {
  if (!isFirstInstance) return
  electronApp.setAppUserModelId('com.headtracker.app')

  // Default open or close DevTools by F12 in development
  // and ignore CommandOrControl + R in production.
  app.on('browser-window-created', (_, window) => {
    optimizer.watchWindowShortcuts(window)
  })

  ipcMain.handle(BACKEND_IPC.getStatus, () => backend.getStatus())
  ipcMain.handle(BACKEND_IPC.restart, () => backend.restart())
  ipcMain.handle(DIALOG_IPC.pickFolder, async (event, title: string, defaultPath?: string) => {
    const window = BrowserWindow.fromWebContents(event.sender)
    const options: Electron.OpenDialogOptions = {
      title,
      defaultPath: defaultPath || undefined,
      properties: ['openDirectory']
    }
    const result = window
      ? await dialog.showOpenDialog(window, options)
      : await dialog.showOpenDialog(options)
    return result.canceled ? null : (result.filePaths[0] ?? null)
  })

  // show the window immediately, the backend starts in parallel (the UI shows the progress)
  createWindow()
  void backend.start()

  app.on('activate', function () {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit()
  }
})

// Never leave the Python process orphaned - it holds the cameras exclusively.
// Quitting waits until it has stopped cleanly (log complete, cameras released).
let backendStopped = false
app.on('will-quit', (event) => {
  if (backendStopped) return
  event.preventDefault()
  void backend.stop().finally(() => {
    backendStopped = true
    app.quit()
  })
})
