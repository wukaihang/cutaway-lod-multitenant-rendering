/* S0 顺序诊断。以可见画布的 drawImage 提交作为两类反馈共同的软件呈现端点。 */
'use strict';
const now = () => performance.now();
const nextFrame = () => new Promise(resolve => requestAnimationFrame(resolve));
const sha256 = async data => Array.from(
  new Uint8Array(await crypto.subtle.digest('SHA-256', data)),
  b => b.toString(16).padStart(2, '0')).join('');

async function post(path, message) {
  const response = await fetch(path, {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({...message, time_origin: performance.timeOrigin})
  });
  if (!response.ok) throw new Error(path + ' HTTP ' + response.status);
  return response;
}

async function startDiagnostic() {
  const status = document.getElementById('status');
  const start = document.getElementById('start');
  const screen = document.getElementById('screen');
  const context = screen.getContext('2d', {alpha: false});
  const offscreen = document.createElement('canvas');
  const config = await (await fetch('/config')).json();
  const raw = [];
  let preview, hash;
  const init = {user_agent: navigator.userAgent, pixel_ratio: devicePixelRatio,
                visibility: document.visibilityState, init_ms: now()};
  if (config.proxy) {
    const p = config.proxy;
    const data = await (await fetch('/proxy')).arrayBuffer();
    init.recv_ms = now();
    init.init_bytes = data.byteLength;
    hash = await sha256(data);
    if (hash !== p.sha256) throw new Error('代理 SHA-256 不匹配');
    offscreen.width = p.quality.width;
    offscreen.height = p.quality.height;
    preview = Ch3Preview.createCh3Preview(offscreen, (kind, body) => raw.push(body));
    preview.init(p);
    preview.uploadVolume({data: new Float32Array(data), shape: p.shape});
    init.webgl = preview.info();
  }
  init.ready_ms = now();
  await post('/init', {...init, raw: raw.splice(0)});
  status.textContent = config.inputs[0].version.session_id + ' · ' + config.inputs.length + ' 个输入';
  start.disabled = false;
  await new Promise(resolve => { start.onclick = resolve; });
  start.disabled = true;
  let nextInput;
  for (const x of config.inputs) {
    if (document.hidden) throw new Error('页面处于后台');
    const m = {index: x.index, input_ms: nextInput ?? now()};
    nextInput = undefined;
    screen.width = x.target.width;
    screen.height = x.target.height;
    if (x.action.proxy_level !== 'P0') {
      preview.setTransfer(x.transfer);
      preview.setView(x.view);
      preview.render();
      context.drawImage(offscreen, 0, 0, screen.width, screen.height);
      m.proxy_ms = now();
      m.proxy_sha256 = hash;
      m.raw = raw.splice(0);
    }
    m.sent_ms = now();
    const response = await post('/render', m);
    if (response.status === 204) {
      status.textContent += '\n' + x.index + ' ' + x.fault;
      continue;
    }
    const ack = {index: x.index, sent_ms: m.sent_ms};
    let bitmap;
    try {
      const data = await response.arrayBuffer();
      ack.recv_ms = now();
      ack.bytes = data.byteLength;
      if (x.fault === 'stale') nextInput = ack.next_input_ms = now();
      const f = JSON.parse(response.headers.get('X-Frame'));
      bitmap = await createImageBitmap(new Blob([data], {type:'image/png'}));
      ack.decoded_ms = now();
      ack.width = bitmap.width;
      ack.height = bitmap.height;
      ack.sha256 = await sha256(data);
      const valid = f.request_id === x.request_id && f.scene_hash === x.scene_hash &&
        Object.keys(x.version).every(k => x.version[k] === f.version[k]) &&
        Object.keys(x.target).every(k => x.target[k] === f.quality[k]) &&
        f.payload_sha256 === ack.sha256 && f.decision.decision === 'accept' &&
        screen.width === bitmap.width && screen.height === bitmap.height &&
        nextInput === undefined;
      ack.validated_ms = now();
      if (!valid) throw new Error(nextInput !== undefined ? 'stale' :
        (f.decision.decision === 'accept' ? 'integrity_error' : f.decision.decision));
      if (document.hidden || context.isContextLost?.()) throw new Error('canvas_unavailable');
      context.drawImage(bitmap, 0, 0);
      ack.composed_ms = now();
      ack.presented_ms = ack.composed_ms;
      if (x.phase === 'static' && x.stable_s) {
        do {
          await nextFrame();
          if (document.hidden || context.isContextLost?.()) break;
          if (now() - ack.presented_ms >= x.stable_s * 1000) {
            ack.stable_ms = now();
            break;
          }
        } while (true);
      }
    } catch (error) {
      ack.error = error.message;
      ack.error_ms = now();
    } finally {
      bitmap?.close();
    }
    await post('/ack', ack);
    status.textContent += '\n' + x.index + ' ' + (ack.error || ack.sha256);
  }
  preview?.dispose();
  await post('/done', {done_ms: now()});
  status.textContent += '\n诊断输入已排空';
}

startDiagnostic().catch(error => {
  document.getElementById('status').textContent = error.message;
  post('/error', {error:error.message, error_ms:now()}).catch(() => {});
});
