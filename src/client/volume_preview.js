/* DELEGATE-ENG-005 WebGL2 端侧体预览模块（无构建步骤，可被浏览器直接加载）。
 *
 * 本模块只定义可调用接口与真实 WebGL2 调用；不运行实验、不联网、不装依赖。
 * 呈现事件由 onEvent 回调交给宿主，时间戳为浏览器呈现代理（软件语义），
 * 不能推断物理显示时间，也不代表任何 Mac 实测结果。
 *
 * 用法（在具备 WebGL2 的浏览器上下文中）：
 *   const api = Ch3Preview.createCh3Preview(canvas, (kind, payload) => {...});
 *   api.init({ vertexSource, fragmentSource });
 *   api.uploadVolume({ data, shape:[z,y,x], categorical:false });
 *   api.setTransfer([{t:0, rgba:[0,0,0,0]}, {t:1, rgba:[1,1,1,1]}]);
 *   api.setView({ cameraObj:[1.6,0,0], targetObj:[0,0,0], step:0.004 });
 *   api.render();
 *   api.info();   // 核验 MAX_3D_TEXTURE_SIZE / 浮点线性过滤等
 *   api.dispose();
 */
(function (root) {
  'use strict';

  function createCh3Preview(canvas, onEvent) {
    if (!canvas || typeof canvas.getContext !== 'function') {
      throw new Error('INVALID_CANVAS');
    }
    // WebGL2 上下文是硬前提；拿不到即 fail closed，不退回 WebGL1。
    var gl = canvas.getContext("webgl2", {
      antialias: false,
      alpha: true,
      premultipliedAlpha: true,
      depth: false,
      preserveDrawingBuffer: true
    });
    if (!gl) {
      throw new Error('WEBGL2_UNAVAILABLE');
    }

    var program = null;
    var vao = null;
    var cubeBuffer = null;
    var volumeTex = null;
    var transferTex = null;
    var uniform = {};
    var eventCounter = 0;
    var view = {
      cameraObj: [1.6, 0.0, 0.0],
      targetObj: [0.0, 0.0, 0.0],
      up: [0.0, 1.0, 0.0],
      extent: [1, 1, 1],
      fov: 0.6,
      step: 0.004,
      alphaScale: 1.0,
      clip: [0.0, 0.0, 0.0, 1e6]
    };
    var volumeInfo = { shape: null, categorical: false, filter: null, internalFormat: null };

    function fire(kind, payload) {
      eventCounter += 1;
      var body = {
        event: kind,
        counter: eventCounter,
        observed_at_ms: performance.now(),
        clock_domain: 'browser_proxy',
        note: '浏览器呈现代理：仅软件呈现语义，非物理显示时间，非实测结果'
      };
      for (var k in payload) {
        if (Object.prototype.hasOwnProperty.call(payload, k)) {
          body[k] = payload[k];
        }
      }
      if (typeof onEvent === 'function') {
        onEvent(kind, body);
      }
      return body;
    }

    function compile(type, source) {
      var sh = gl.createShader(type);
      gl.shaderSource(sh, source);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
        var log = gl.getShaderInfoLog(sh);
        gl.deleteShader(sh);
        throw new Error('SHADER_COMPILE_FAILED: ' + log);
      }
      return sh;
    }

    function cubeCorners() {
      // 单位立方体 [-0.5,0.5]^3 的 12 个三角形（36 顶点），仅位置属性。
      var v = [
        [-0.5,-0.5,-0.5], [ 0.5,-0.5,-0.5], [ 0.5, 0.5,-0.5], [-0.5, 0.5,-0.5],
        [-0.5,-0.5, 0.5], [ 0.5,-0.5, 0.5], [ 0.5, 0.5, 0.5], [-0.5, 0.5, 0.5]
      ];
      var faces = [
        [0,1,2, 0,2,3], [4,6,5, 4,7,6], [0,4,5, 0,5,1],
        [1,5,6, 1,6,2], [2,6,7, 2,7,3], [3,7,4, 3,4,0]
      ];
      var out = [];
      for (var f = 0; f < faces.length; f++) {
        for (var i = 0; i < faces[f].length; i++) {
          out = out.concat(v[faces[f][i]]);
        }
      }
      return new Float32Array(out);
    }

    function init(config) {
      config = config || {};
      if (!config.vertexSource || !config.fragmentSource) {
        throw new Error('MISSING_SHADER_SOURCE');
      }
      var vs = compile(gl.VERTEX_SHADER, config.vertexSource);
      var fs = compile(gl.FRAGMENT_SHADER, config.fragmentSource);
      program = gl.createProgram();
      gl.attachShader(program, vs);
      gl.attachShader(program, fs);
      gl.linkProgram(program);
      gl.deleteShader(vs);
      gl.deleteShader(fs);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
        var log = gl.getProgramInfoLog(program);
        gl.deleteProgram(program);
        program = null;
        throw new Error('PROGRAM_LINK_FAILED: ' + log);
      }

      vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      cubeBuffer = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, cubeBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, cubeCorners(), gl.STATIC_DRAW);
      var loc = gl.getAttribLocation(program, 'aPosition');
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 3, gl.FLOAT, false, 0, 0);
      gl.bindVertexArray(null);

      uniform = {
        uViewProj: gl.getUniformLocation(program, 'uViewProj'),
        uVolume: gl.getUniformLocation(program, 'uVolume'),
        uTransfer: gl.getUniformLocation(program, 'uTransfer'),
        uScale: gl.getUniformLocation(program, 'uScale'),
        uCameraObj: gl.getUniformLocation(program, 'uCameraObj'),
        uStep: gl.getUniformLocation(program, 'uStep'),
        uAlphaScale: gl.getUniformLocation(program, 'uAlphaScale'),
        uClipPlane: gl.getUniformLocation(program, 'uClipPlane'),
        uCategorical: gl.getUniformLocation(program, 'uCategorical'),
        uMaxSteps: gl.getUniformLocation(program, 'uMaxSteps')
      };

      transferTex = gl.createTexture();
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, transferTex);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      setTransfer(config.transfer || [
        {t: 0.0, rgba: [0, 0, 0, 0]},
        {t: 1.0, rgba: [1, 1, 1, 0.35]}
      ]);

      gl.disable(gl.DEPTH_TEST);
      gl.enable(gl.CULL_FACE);
      gl.cullFace(gl.BACK);   // 三角形朝内，保留射线出口面
      fire('preview_initialized', { version: gl.getParameter(gl.VERSION) });
      return { ok: true, version: gl.getParameter(gl.VERSION) };
    }

    function uploadVolume(opts) {
      if (!program) throw new Error('NOT_INITIALIZED');
      var shape = opts.shape;            // [z, y, x]
      if (!shape || shape.length !== 3) throw new Error('BAD_SHAPE');
      var categorical = !!opts.categorical;
      var data = opts.data;
      if (!data || data.length !== shape[0] * shape[1] * shape[2]) {
        throw new Error('DATA_SIZE_MISMATCH');
      }
      var internalFormat = categorical ? gl.R8 : gl.R32F;
      var format = categorical ? gl.RED : gl.RED;
      var type = categorical ? gl.UNSIGNED_BYTE : gl.FLOAT;
      var filter = gl.NEAREST;
      if (!categorical && gl.getExtension('OES_texture_float_linear')) {
        filter = gl.LINEAR;
      }

      if (volumeTex) gl.deleteTexture(volumeTex);
      volumeTex = gl.createTexture();
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_3D, volumeTex);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MAG_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_WRAP_R, gl.CLAMP_TO_EDGE);
      gl.texImage3D(gl.TEXTURE_3D, 0, internalFormat,
                    shape[2], shape[1], shape[0], 0, format, type, data);
      if (gl.getError() !== gl.NO_ERROR) throw new Error('VOLUME_UPLOAD_FAILED');

      volumeInfo = {
        shape: shape.slice(), categorical: categorical,
        filter: (filter === gl.LINEAR) ? 'linear' : 'nearest',
        internalFormat: categorical ? 'R8' : 'R32F'
      };
      fire('proxy_uploaded', { shape: volumeInfo.shape,
                               categorical: categorical, filter: volumeInfo.filter });
      return { ok: true, info: volumeInfo };
    }

    function setTransfer(stops) {
      if (!stops || stops.length < 2) throw new Error('BAD_TRANSFER');
      var pixels = new Uint8Array(256 * 4);
      var sorted = stops.slice().sort(function (a, b) { return a.t - b.t; });
      for (var i = 0; i < 256; i++) {
        var t = i / 255.0;
        var lo = sorted[0], hi = sorted[sorted.length - 1];
        for (var s = 0; s < sorted.length - 1; s++) {
          if (t >= sorted[s].t && t <= sorted[s + 1].t) {
            lo = sorted[s]; hi = sorted[s + 1]; break;
          }
        }
        var span = (hi.t - lo.t) || 1.0;
        var w = Math.min(1.0, Math.max(0.0, (t - lo.t) / span));
        for (var c = 0; c < 4; c++) {
          pixels[i * 4 + c] = Math.round(255 * (lo.rgba[c] * (1 - w) + hi.rgba[c] * w));
        }
      }
      if (!transferTex) throw new Error('NOT_INITIALIZED');
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, transferTex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 256, 1, 0, gl.RGBA,
                    gl.UNSIGNED_BYTE, pixels);
      return { ok: true };
    }

    function perspective(fov, aspect, near, far) {
      var f = 1.0 / Math.tan(fov / 2);
      var nf = 1.0 / (near - far);
      return new Float32Array([
        f / aspect, 0, 0, 0,
        0, f, 0, 0,
        0, 0, (far + near) * nf, -1,
        0, 0, 2 * far * near * nf, 0
      ]);
    }

    function lookAt(eye, center, up) {
      function sub(a, b) { return [a[0]-b[0], a[1]-b[1], a[2]-b[2]]; }
      function norm(v) { var l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0]/l, v[1]/l, v[2]/l]; }
      function cross(a, b) { return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]; }
      var z = norm(sub(eye, center));
      var x = norm(cross(up, z));
      var y = cross(z, x);
      return new Float32Array([
        x[0], y[0], z[0], 0,
        x[1], y[1], z[1], 0,
        x[2], y[2], z[2], 0,
        -(x[0]*eye[0]+x[1]*eye[1]+x[2]*eye[2]),
        -(y[0]*eye[0]+y[1]*eye[1]+y[2]*eye[2]),
        -(z[0]*eye[0]+z[1]*eye[1]+z[2]*eye[2]), 1
      ]);
    }

    function multiply(a, b) {  // column-major: a * b
      var out = new Float32Array(16);
      for (var c = 0; c < 4; c++) {
        for (var r = 0; r < 4; r++) {
          var sum = 0;
          for (var k = 0; k < 4; k++) sum += a[k * 4 + r] * b[c * 4 + k];
          out[c * 4 + r] = sum;
        }
      }
      return out;
    }

    function setView(opts) {
      opts = opts || {};
      if (opts.cameraObj) view.cameraObj = opts.cameraObj;
      if (opts.targetObj) view.targetObj = opts.targetObj;
      if (opts.up) view.up = opts.up;
      if (typeof opts.fov === 'number') view.fov = opts.fov;
      if (typeof opts.step === 'number') view.step = opts.step;
      if (typeof opts.alphaScale === 'number') view.alphaScale = opts.alphaScale;
      if (opts.clip) view.clip = opts.clip;
      if (opts.extent) view.extent = opts.extent;
      if (view.extent.length !== 3 || !view.extent.every(x => Number.isFinite(x) && x > 0))
        throw new Error('BAD_EXTENT');
      var scale = view.extent.map(x => x / Math.max(...view.extent));
      function world(v) { return v.map((x, i) => x * scale[i]); }
      var aspect = (canvas.width && canvas.height) ? (canvas.width / canvas.height) : 1.0;
      var vp = multiply(perspective(view.fov, aspect, 0.01, 100.0),
                        lookAt(world(view.cameraObj), world(view.targetObj), view.up));
      return { viewProj: vp, scale: scale };
    }

    function render() {
      if (!program || !volumeTex) throw new Error('NOT_READY');
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      var transform = setView({});
      var vp = transform.viewProj;

      gl.useProgram(program);
      gl.bindVertexArray(vao);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_3D, volumeTex);
      gl.uniform1i(uniform.uVolume, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, transferTex);
      gl.uniform1i(uniform.uTransfer, 1);
      gl.uniformMatrix4fv(uniform.uViewProj, false, vp);
      gl.uniform3fv(uniform.uScale, new Float32Array(transform.scale));
      gl.uniform3fv(uniform.uCameraObj, new Float32Array(view.cameraObj));
      gl.uniform1f(uniform.uStep, view.step);
      gl.uniform1f(uniform.uAlphaScale, view.alphaScale);
      gl.uniform4fv(uniform.uClipPlane, new Float32Array(view.clip));
      gl.uniform1i(uniform.uCategorical, volumeInfo.categorical ? 1 : 0);
      gl.uniform1i(uniform.uMaxSteps, Math.min(1024, Math.ceil(2.0 / view.step) + 2));
      gl.drawArrays(gl.TRIANGLES, 0, 36);
      gl.flush();

      // 软件呈现代理时间戳：在 flush 后读取，不能推断物理显示时间。
      var presentedAt = performance.now();
      if (gl.isContextLost() || gl.getError() !== gl.NO_ERROR)
        throw new Error('DRAW_FAILED');
      fire('client_proxy_presented', {
        presented_at_ms: presentedAt,
        shape: volumeInfo.shape,
        categorical: volumeInfo.categorical,
        step: view.step
      });
      return { presentedAtMs: presentedAt };
    }

    function info() {
      return {
        version: gl.getParameter(gl.VERSION),
        max3d: gl.getParameter(gl.MAX_3D_TEXTURE_SIZE),
        floatLinear: !!gl.getExtension('OES_texture_float_linear'),
        volume: volumeInfo,
        note: '需在真实目标设备上由调用方核验，本模块不代表任何实测结果'
      };
    }

    function dispose() {
      if (volumeTex) gl.deleteTexture(volumeTex);
      if (transferTex) gl.deleteTexture(transferTex);
      if (cubeBuffer) gl.deleteBuffer(cubeBuffer);
      if (vao) gl.deleteVertexArray(vao);
      if (program) gl.deleteProgram(program);
      volumeTex = transferTex = cubeBuffer = vao = program = null;
      return { ok: true };
    }

    return {
      init: init,
      uploadVolume: uploadVolume,
      setTransfer: setTransfer,
      setView: setView,
      render: render,
      info: info,
      dispose: dispose
    };
  }

  var api = { createCh3Preview: createCh3Preview };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.Ch3Preview = api;
  }
  return api;
})(typeof window !== 'undefined' ? window : null);
