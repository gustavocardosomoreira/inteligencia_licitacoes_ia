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
    const nginxTemplatePath = fileURLToPath(
      new URL('../../nginx.conf.template', import.meta.url),
    );
    const nginxTemplate = readFileSync(nginxTemplatePath, 'utf8');

    expect(entrypoint).toContain('BACKEND_PORT="${BACKEND_PORT:-8080}"');
    expect(entrypoint).toContain('DNS_RESOLVER="$(awk');
    expect(entrypoint).toContain('*:*) DNS_RESOLVER="[$DNS_RESOLVER]" ;;');
    expect(backendDockerfile).toContain('EXPOSE 8080');
    expect(backendDockerfile).toContain('--port \\"${PORT:-8080}\\"');
    expect(nginxTemplate).toContain('resolver ${DNS_RESOLVER} valid=10s ipv6=on;');
    expect(nginxTemplate).toContain('proxy_pass http://$backend_upstream;');
  });
});
