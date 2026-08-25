import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

describe('Railway frontend proxy contract', () => {
  it('defaults to the port used by Railway web services', () => {
    const entrypointPath = fileURLToPath(
      new URL('../../entrypoint.sh', import.meta.url),
    );
    const entrypoint = readFileSync(entrypointPath, 'utf8');
    const backendDockerfilePath = fileURLToPath(
      new URL('../../../backend/Dockerfile', import.meta.url),
    );
    const backendDockerfile = readFileSync(backendDockerfilePath, 'utf8');

    expect(entrypoint).toContain('BACKEND_PORT="${BACKEND_PORT:-8080}"');
    expect(backendDockerfile).toContain('EXPOSE 8080');
    expect(backendDockerfile).toContain('--port ${PORT:-8080}');
  });
});
