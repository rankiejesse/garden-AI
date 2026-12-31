const MAX_BODY = 4096;
const FORWARD_HEADERS = [
  'authorization', 'content-encoding', 'content-type', 'crypto-key',
  'encryption', 'ttl', 'urgency', 'topic',
];
const PROVIDERS = new Set(['fcm.googleapis.com', 'updates.push.services.mozilla.com', 'web.push.apple.com']);

function reply(status, stage, retryAfter = null) {
  const headers = {'cache-control': 'no-store', 'x-garden-relay-stage': stage};
  if (retryAfter) headers['retry-after'] = retryAfter;
  return new Response(null, {status, headers});
}

function authorized(secret, supplied) {
  if (!secret || secret.length < 32 || !supplied || supplied.length !== secret.length) return false;
  let difference = 0;
  for (let index = 0; index < secret.length; index++) difference |= secret.charCodeAt(index) ^ supplied.charCodeAt(index);
  return difference === 0;
}

function targetUrl(raw) {
  if (!raw || raw.length > 4096) return null;
  try {
    const url = new URL(raw);
    const host = url.hostname;
    if (url.protocol !== 'https:' || url.username || url.password || url.port || url.hash || url.pathname === '/') return null;
    if (!PROVIDERS.has(host) && !host.endsWith('.notify.windows.com') && !host.endsWith('.push.apple.com')) return null;
    if (host === 'fcm.googleapis.com' && !url.pathname.startsWith('/fcm/send/')) return null;
    return url;
  } catch {
    return null;
  }
}

async function boundedBody(request) {
  if (!request.body || Number(request.headers.get('content-length')) > MAX_BODY) return null;
  const reader = request.body.getReader();
  const body = new Uint8Array(MAX_BODY);
  let size = 0;
  while (true) {
    const {done, value} = await reader.read();
    if (done) return size ? body.slice(0, size) : null;
    if (size + value.length > MAX_BODY) { await reader.cancel(); return null; }
    body.set(value, size);
    size += value.length;
  }
}

export default {
  async fetch(request, env) {
    if (!authorized(env.GARDEN_RELAY_TOKEN, request.headers.get('x-garden-relay-token'))) return reply(401, 'auth');
    if (!env.PUSH_RATE_LIMIT) return reply(503, 'config');
    if (!(await env.PUSH_RATE_LIMIT.limit({key: 'garden-push'})).success) return reply(429, 'rate-limit', '60');
    const path = new URL(request.url).pathname;
    try {
      if (path === '/health' && request.method === 'GET') {
        const probe = await fetch('https://fcm.googleapis.com/', {method: 'HEAD', redirect: 'manual', signal: AbortSignal.timeout(8000)});
        if (probe.status >= 500) return reply(502, 'fcm-unreachable');
        return Response.json({relay: 'ok', fcm_http_status: probe.status}, {headers: {'cache-control': 'no-store'}});
      }
      if (path !== '/push' || request.method !== 'POST') return reply(404, 'route');
      const target = targetUrl(request.headers.get('x-garden-push-endpoint'));
      if (!target) return reply(400, 'target');
      const headers = new Headers();
      for (const name of FORWARD_HEADERS) {
        const value = request.headers.get(name);
        if (value !== null) headers.set(name, value);
      }
      if (!headers.has('authorization') || headers.get('content-encoding') !== 'aes128gcm' || !headers.has('ttl')) return reply(400, 'headers');
      const body = await boundedBody(request);
      if (!body) return reply(413, 'body');
      const upstream = await fetch(target, {method: 'POST', headers, body, redirect: 'manual', signal: AbortSignal.timeout(8000)});
      if (upstream.body) await upstream.body.cancel();
      return reply(upstream.status, 'upstream', upstream.headers.get('retry-after'));
    } catch {
      return reply(502, path === '/health' ? 'fcm-unreachable' : 'provider-connection');
    }
  },
};
