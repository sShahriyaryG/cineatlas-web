import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

const frontendRoot = new URL('../', import.meta.url);
const packageInfo = JSON.parse(readFileSync(new URL('package.json', frontendRoot), 'utf8'));
const lock = JSON.parse(readFileSync(new URL('package-lock.json', frontendRoot), 'utf8'));
const backendPath = new URL('../backend/app/main.py', frontendRoot);
const readmePath = new URL('../README.md', frontendRoot);

// The Docker frontend image contains only frontend/; CI checks out the entire repo.
test('frontend package and package-lock root versions agree', () => {
  assert.match(packageInfo.version, /^\d+\.\d+\.\d+$/);
  assert.equal(lock.version, packageInfo.version);
  assert.equal(lock.packages[''].version, packageInfo.version);
});

// Verify the backend and README whenever the full repository is present (e.g. CI).
// Explicitly skip, rather than silently pass, in a frontend-only Docker image.
test('FastAPI and README release versions match the frontend', (t) => {
  if (!existsSync(backendPath) || !existsSync(readmePath)) {
    t.skip('Backend and README sources are absent from the frontend-only Docker image; full-repository CI checks them.');
    return;
  }
  const backend = readFileSync(backendPath, 'utf8');
  const readme = readFileSync(readmePath, 'utf8');
  const match = backend.match(/FastAPI\([^\n]*version=['"](\d+\.\d+\.\d+)['"]/);
  assert.ok(match, 'FastAPI must declare an explicit semver version');
  assert.equal(match[1], packageInfo.version);
  assert.ok(readme.includes(`**v${packageInfo.version} ·`), 'README must name the same release');
});
