import assert from 'node:assert/strict';
import {test} from 'node:test';
import worker from './worker.mjs';

const token = 'test-only-secret-that-is-at-least-32-characters';
const env = {GARDEN_RELAY_TOKEN: token, PUSH_RATE_LIMIT: {limit: async () => ({success: true})}};
const endpoint = 'https://fcm.googleapis.com/fcm/send/test';
const encrypted = Uint8Array.of(0,23,130,255);
const request = (target = endpoint, options = {}) => new Request('https://relay.example.test/push', {
  method: 'POST', body: encrypted,
  headers: {
    'x-garden-relay-token': token, 'x-garden-push-endpoint': target, authorization: 'vapid test',
    'content-encoding': 'aes128gcm', ttl: '3600', cookie: 'never forward',
    ...options,
  },
});

test('forwards ciphertext and provider headers, refuses to follow redirects', async t => {
  const forward = t.mock.method(globalThis,'fetch',async (url,init)=>{
    assert.equal(url.href,endpoint);
    assert.deepEqual(init.body,encrypted);
    assert.equal(init.headers.get('authorization'),'vapid test');
    assert.equal(init.headers.get('ttl'),'3600');
    assert.equal(init.headers.get('cookie'),null);
    assert.equal(init.headers.get('x-garden-relay-token'),null);
    assert.equal(init.redirect,'manual');
    return new Response(null,{status:307,headers:{location:'https://other.example.test'}});
  });
  const response=await worker.fetch(request(),env);
  assert.equal(response.status,307);
  assert.equal(response.headers.get('location'),null);
  assert.equal(response.headers.get('x-garden-relay-stage'),'upstream');
  assert.equal(forward.mock.callCount(),1);
});

test('blocks unauthenticated, unlisted, oversized and over-limit requests', async t => {
  const forward=t.mock.method(globalThis,'fetch',()=>{throw Error('unexpected outbound request');});
  assert.equal((await worker.fetch(request(endpoint,{'x-garden-relay-token':'wrong'}),env)).status,401);
  for(const target of ['https://fcm.googleapis.com.evil.test/fcm/send/test',
    'https://localhost/fcm/send/test','https://fcm.googleapis.com/v1/projects/other','http://fcm.googleapis.com/fcm/send/test']){
    assert.equal((await worker.fetch(request(target),env)).status,400);
  }
  assert.equal((await worker.fetch(request(endpoint,{'content-length':'4097'}),env)).status,413);
  const throttled={...env,PUSH_RATE_LIMIT:{limit:async()=>({success:false})}};
  assert.equal((await worker.fetch(request(),throttled)).status,429);
  assert.equal(forward.mock.callCount(),0);
});

test('probe uses only the fixed FCM destination', async t => {
  t.mock.method(globalThis,'fetch',async (url,init)=>{
    assert.equal(url,'https://fcm.googleapis.com/');
    assert.equal(init.redirect,'manual');
    return new Response(null,{status:404});
  });
  const result=await worker.fetch(new Request('https://relay.example.test/health',{
    headers:{'x-garden-relay-token':token},
  }),env);
  assert.deepEqual(await result.json(),{relay:'ok',fcm_http_status:404});
});
