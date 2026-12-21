/**
 * Starts and monitors the Python backend (python -m ps3eye serve).
 *
 * - Installed app: the bundled backend program (PyInstaller, resources/backend/)
 * - From source: Python PS3EYE_PYTHON, otherwise <project root>/.venv
 * - Port: chosen freely, the backend only listens on 127.0.0.1
 * - Ready as soon as /api/health answers; if the process dies, the status
 *   changes to "failed" (with the last log lines) and the UI offers a restart
 * - PS3EYE_BACKEND_URL=http://127.0.0.1:8765: attach to an already running
 *   backend instead of starting one (e.g. for debugging in the IDE)
 * - --fake (or PS3EYE_FAKE=1): synthetic cameras instead of real devices
 * - Stopping: the backend watches its stdin (serve --watch-stdin). Closing the
 *   pipe lets it stop the session (log file complete, cameras released) and exit;
 *   only if it does not, the process tree is killed. If this app dies, the OS
 *   closes the pipe - the backend then exits by itself instead of lingering.
 */

import { ChildProcess, spawn, spawnSync } from 'child_process'
import { existsSync } from 'fs'
import { createServer } from 'net'
import { join, resolve } from 'path'

import type { BackendStatus } from '../shared/backend'

const HEALTH_TIMEOUT_MS = 30_000
const GRACEFUL_EXIT_MS = 6_000 // serve cuts open connections after 3 s
const LOG_LINES = 200

type Listener = (status: BackendStatus) => void

function freePort(): Promise<number> {
  return new Promise((res, rej) => {
    const server = createServer()
    server.unref()
    server.on('error', rej)
    server.listen(0, '127.0.0.1', () => {
      const address = server.address()
      server.close(() => (typeof address === 'object' && address ? res(address.port) : rej()))
    })
  })
}

function pythonExecutable(projectRoot: string): string {
  if (process.env.PS3EYE_PYTHON) return process.env.PS3EYE_PYTHON
  return process.platform === 'win32'
    ? join(projectRoot, '.venv', 'Scripts', 'python.exe')
    : join(projectRoot, '.venv', 'bin', 'python')
}

interface BackendCommand {
  file: string
  args: string[]
  cwd: string
  /** what to do if file is missing */
  hint: string
}

/** The bundled program in the installed app, the project's Python when running from source. */
function backendCommand(projectRoot: string, bundledDir: string | null): BackendCommand {
  if (bundledDir) {
    const name = process.platform === 'win32' ? 'headtracker-backend.exe' : 'headtracker-backend'
    return {
      file: join(bundledDir, name),
      args: [],
      cwd: bundledDir,
      hint: 'The installation is incomplete - reinstall Head Tracker.'
    }
  }
  return {
    file: pythonExecutable(projectRoot),
    args: ['-m', 'ps3eye'],
    cwd: resolve(projectRoot, 'backend'),
    hint: 'Create the venv (see README) or set PS3EYE_PYTHON.'
  }
}

export class BackendProcess {
  private child: ChildProcess | null = null
  private listeners = new Set<Listener>()
  private stopping = false
  private status: BackendStatus

  constructor(
    private readonly projectRoot: string,
    private readonly fakeCameras: boolean,
    /** folder of the bundled backend (installed app), null = run from source */
    private readonly bundledDir: string | null = null
  ) {
    this.status = {
      phase: 'stopped',
      url: null,
      attached: false,
      fakeCameras,
      error: null,
      log: []
    }
  }

  getStatus(): BackendStatus {
    return this.status
  }

  onStatus(listener: Listener): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  private update(patch: Partial<BackendStatus>): void {
    this.status = { ...this.status, ...patch }
    for (const listener of this.listeners) listener(this.status)
  }

  private appendLog(chunk: Buffer, stream: 'out' | 'err'): void {
    const lines = chunk.toString().split(/\r?\n/).filter(Boolean)
    for (const line of lines) (stream === 'err' ? console.error : console.log)(`[backend] ${line}`)
    // no update() per line - the logs travel along with the next status change
    this.status = { ...this.status, log: [...this.status.log, ...lines].slice(-LOG_LINES) }
  }

  async start(): Promise<void> {
    const external = process.env.PS3EYE_BACKEND_URL
    if (external) {
      this.update({ phase: 'starting', url: external, attached: true, error: null })
      await this.waitForHealth(external)
      return
    }

    const command = backendCommand(this.projectRoot, this.bundledDir)
    if (!existsSync(command.file)) {
      this.update({
        phase: 'failed',
        error: `Backend not found at ${command.file}. ${command.hint}`
      })
      return
    }

    const port = await freePort()
    const url = `http://127.0.0.1:${port}`
    const args = [...command.args, 'serve', '--port', String(port), '--watch-stdin']
    if (this.fakeCameras) args.push('--fake')

    this.stopping = false
    this.update({ phase: 'starting', url, attached: false, error: null, log: [] })

    const env: NodeJS.ProcessEnv = { ...process.env, PYTHONUNBUFFERED: '1' }
    delete env.ELECTRON_RUN_AS_NODE // inherited from VS Code terminals, irrelevant for Python
    const child = spawn(command.file, args, {
      cwd: command.cwd,
      env,
      stdio: ['pipe', 'pipe', 'pipe'], // stdin = lifeline, see stop()
      windowsHide: true
    })
    this.child = child
    child.stdin?.on('error', () => {}) // EPIPE when the backend is already gone
    child.stdout?.on('data', (c: Buffer) => this.appendLog(c, 'out'))
    child.stderr?.on('data', (c: Buffer) => this.appendLog(c, 'err'))
    child.on('error', (err) => this.update({ phase: 'failed', error: err.message }))
    child.on('exit', (code, signal) => {
      if (this.child !== child) return
      this.child = null
      if (this.stopping) {
        // stopped after a failed start: keep showing why
        if (this.status.phase !== 'failed') this.update({ phase: 'stopped' })
      } else {
        this.update({
          phase: 'failed',
          error: `Backend exited unexpectedly (${signal ?? `code ${code}`})`
        })
      }
    })

    await this.waitForHealth(url)
  }

  private async waitForHealth(url: string): Promise<void> {
    const deadline = Date.now() + HEALTH_TIMEOUT_MS
    while (Date.now() < deadline) {
      if (this.status.phase === 'failed') return // process already dead
      try {
        const res = await fetch(`${url}/api/health`)
        if (res.ok) {
          const health = (await res.json()) as { fake_cameras?: boolean }
          this.update({ phase: 'ready', fakeCameras: Boolean(health.fake_cameras) })
          return
        }
      } catch {
        // not reachable yet
      }
      await new Promise((r) => setTimeout(r, 250))
    }
    this.update({
      phase: 'failed',
      error: `Backend did not respond within ${HEALTH_TIMEOUT_MS / 1000}s`
    })
    await this.stop()
  }

  /** Ends the backend: cleanly via its stdin, killed only if it does not exit in time. */
  async stop(): Promise<void> {
    this.stopping = true
    const child = this.child
    if (child?.pid && child.exitCode === null && child.signalCode === null) {
      const exited = new Promise<boolean>((res) => {
        const timer = setTimeout(() => res(false), GRACEFUL_EXIT_MS)
        child.once('exit', () => {
          clearTimeout(timer)
          res(true)
        })
      })
      child.stdin?.end()
      if (!(await exited)) {
        console.warn('[backend] did not exit in time - killing it')
        killTree(child)
      }
    }
    if (this.child === child) this.child = null
    if (this.status.attached) this.update({ phase: 'stopped' })
  }

  async restart(): Promise<void> {
    await this.stop()
    await this.start()
  }
}

function killTree(child: ChildProcess): void {
  if (process.platform === 'win32') {
    // .venv\Scripts\python.exe is only a launcher that starts the real
    // interpreter as a child process - kill() would only hit the launcher,
    // the interpreter (holding the cameras) would keep running. So kill the whole tree.
    spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true })
  } else {
    child.kill()
  }
}
