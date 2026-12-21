// Bundles the Python backend into one folder with PyInstaller (backend/dist/headtracker-backend),
// which electron-builder copies into the installer. Usage: npm run build:backend (part of npm run dist).
// Needs the project venv with the build extra: .venv\Scripts\pip install -e "backend[ps3eye,build]"
import { execFileSync } from 'child_process'
import { join, resolve } from 'path'

const root = resolve(import.meta.dirname, '..', '..')
const backend = join(root, 'backend')
const python =
  process.env.PS3EYE_PYTHON ??
  (process.platform === 'win32'
    ? join(root, '.venv', 'Scripts', 'python.exe')
    : join(root, '.venv', 'bin', 'python'))

execFileSync(
  python,
  [
    '-m',
    'PyInstaller',
    join('packaging', 'headtracker-backend.spec'),
    '--noconfirm',
    '--distpath',
    'dist',
    '--workpath',
    join('build', 'pyinstaller')
  ],
  { cwd: backend, stdio: 'inherit' }
)
