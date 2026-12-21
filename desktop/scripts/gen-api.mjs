// Generates src/renderer/src/lib/api-types.ts from the backend's OpenAPI schema.
// Usage: npm run gen:api (after changing backend routes/models).
import { execFileSync } from 'child_process'
import { mkdtempSync, rmSync } from 'fs'
import { tmpdir } from 'os'
import { join, resolve } from 'path'

const root = resolve(import.meta.dirname, '..', '..')
const python =
  process.env.PS3EYE_PYTHON ??
  (process.platform === 'win32'
    ? join(root, '.venv', 'Scripts', 'python.exe')
    : join(root, '.venv', 'bin', 'python'))

const dir = mkdtempSync(join(tmpdir(), 'ps3eye-openapi-'))
const schema = join(dir, 'openapi.json')
try {
  execFileSync(python, ['-m', 'ps3eye', 'openapi', '--out', schema], {
    cwd: join(root, 'backend'),
    stdio: 'inherit'
  })
  execFileSync(
    process.execPath,
    [
      join(import.meta.dirname, '..', 'node_modules', 'openapi-typescript', 'bin', 'cli.js'),
      schema,
      '-o',
      join(import.meta.dirname, '..', 'src', 'renderer', 'src', 'lib', 'api-types.ts')
    ],
    { stdio: 'inherit' }
  )
} finally {
  rmSync(dir, { recursive: true, force: true })
}
