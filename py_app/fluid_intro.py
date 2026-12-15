"""Interactive WebGL2 Navier-Stokes Axitex Logo Fluid Simulation generated from Python."""

FLUID_INTRO_JS = r"""
(function() {
  const AXITEX_PALETTE = [
    [0.72, 0.12, 0.14],
    [0.95, 0.42, 0.11],
    [0.86, 0.22, 0.18],
    [0.98, 0.58, 0.16],
    [0.58, 0.09, 0.12]
  ];

  function randColor(scale) {
    const b = AXITEX_PALETTE[Math.floor(Math.random() * AXITEX_PALETTE.length)];
    const j = 0.88 + Math.random() * 0.24;
    return [b[0] * scale * j, b[1] * scale * j, b[2] * scale * j];
  }

  function start2DFallback(canvas, reducedMotion) {
    const ctx = canvas.getContext("2d");
    if (!ctx) return function() {};
    function resize() {
      canvas.width = Math.max(2, canvas.clientWidth);
      canvas.height = Math.max(2, canvas.clientHeight);
    }
    resize();
    window.addEventListener("resize", resize);
    const plumes = [];
    const cols = ["rgba(139,30,32,0.45)", "rgba(230,106,31,0.42)", "rgba(184,41,45,0.38)"];
    function onMove(e) {
      const r = canvas.getBoundingClientRect();
      plumes.push({
        x: e.clientX - r.left, y: e.clientY - r.top,
        vx: (Math.random() - 0.5) * 2.4, vy: (Math.random() - 0.5) * 2.4,
        r: 78 + Math.random() * 48, life: 1,
        c: cols[Math.floor(Math.random() * cols.length)]
      });
      if (plumes.length > 60) plumes.shift();
    }
    window.addEventListener("mousemove", onMove);
    let raf = 0, t = 0;
    ctx.fillStyle = "#0D0A0A";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    function draw() {
      t += 0.015;
      ctx.fillStyle = "rgba(13,10,10,0.14)";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      if (!reducedMotion && plumes.length < 24) {
        plumes.push({
          x: canvas.width * (0.5 + Math.cos(t) * 0.26),
          y: canvas.height * (0.5 + Math.sin(t * 1.3) * 0.22),
          vx: -Math.sin(t) * 1.4, vy: Math.cos(t * 1.3) * 1.4,
          r: 92, life: 1, c: cols[Math.floor(t * 2) % cols.length]
        });
      }
      ctx.globalCompositeOperation = "lighter";
      for (let i = plumes.length - 1; i >= 0; i--) {
        const p = plumes[i];
        p.x += p.vx; p.y += p.vy; p.life -= 0.012;
        if (p.life <= 0) { plumes.splice(i, 1); continue; }
        const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r);
        g.addColorStop(0, p.c); g.addColorStop(1, "rgba(0,0,0,0)");
        ctx.globalAlpha = p.life; ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2); ctx.fill();
      }
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
      if (!reducedMotion) raf = requestAnimationFrame(draw);
    }
    draw();
    return function() {
      cancelAnimationFrame(raf);
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("resize", resize);
    };
  }

  function tryWebGL2(gl, canvas, supportsLinear) {
    const SIM_RES = 128, DYE_RES = 512, PRESS_ITERS = 16;
    const filter = supportsLinear ? gl.LINEAR : gl.NEAREST;

    function compile(type, src) {
      const s = gl.createShader(type);
      if (!s) return null;
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) { gl.deleteShader(s); return null; }
      return s;
    }
    function makeProg(vs, fs) {
      const v = compile(gl.VERTEX_SHADER, vs), f = compile(gl.FRAGMENT_SHADER, fs);
      if (!v || !f) return null;
      const p = gl.createProgram();
      gl.attachShader(p, v); gl.attachShader(p, f); gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) { gl.deleteProgram(p); return null; }
      const u = {};
      const cnt = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < cnt; i++) {
        const info = gl.getActiveUniform(p, i);
        if (info) u[info.name] = gl.getUniformLocation(p, info.name);
      }
      return { p, u };
    }

    const baseV = `#version 300 es
      precision highp float;
      in vec2 aPosition;
      out vec2 vUv; out vec2 vL; out vec2 vR; out vec2 vT; out vec2 vB;
      uniform vec2 texelSize;
      void main() {
        vUv = aPosition * 0.5 + 0.5;
        vL = vUv - vec2(texelSize.x, 0.0); vR = vUv + vec2(texelSize.x, 0.0);
        vT = vUv + vec2(0.0, texelSize.y); vB = vUv - vec2(0.0, texelSize.y);
        gl_Position = vec4(aPosition, 0.0, 1.0);
      }`;

    const splatP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; out vec4 fragColor;
      uniform sampler2D uTarget; uniform float aspectRatio; uniform vec3 color; uniform vec2 point; uniform float radius;
      void main() {
        vec2 p = vUv - point.xy; p.x *= aspectRatio;
        vec3 s = exp(-dot(p, p) / radius) * color;
        fragColor = vec4(texture(uTarget, vUv).xyz + s, 1.0);
      }`);

    const advP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; out vec4 fragColor;
      uniform sampler2D uVelocity; uniform sampler2D uSource; uniform vec2 texelSize; uniform float dt; uniform float dissipation;
      void main() {
        vec2 coord = vUv - dt * texture(uVelocity, vUv).xy * texelSize;
        fragColor = dissipation * texture(uSource, coord); fragColor.a = 1.0;
      }`);

    const divP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; in vec2 vL; in vec2 vR; in vec2 vT; in vec2 vB; out vec4 fragColor;
      uniform sampler2D uVelocity;
      void main() {
        float L = texture(uVelocity, vL).x, R = texture(uVelocity, vR).x;
        float T = texture(uVelocity, vT).y, B = texture(uVelocity, vB).y;
        vec2 C = texture(uVelocity, vUv).xy;
        if (vL.x < 0.0) L = -C.x; if (vR.x > 1.0) R = -C.x;
        if (vT.y > 1.0) T = -C.y; if (vB.y < 0.0) B = -C.y;
        fragColor = vec4(0.5 * (R - L + T - B), 0.0, 0.0, 1.0);
      }`);

    const curlP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; in vec2 vL; in vec2 vR; in vec2 vT; in vec2 vB; out vec4 fragColor;
      uniform sampler2D uVelocity;
      void main() {
        float L = texture(uVelocity, vL).y, R = texture(uVelocity, vR).y;
        float T = texture(uVelocity, vT).x, B = texture(uVelocity, vB).x;
        fragColor = vec4(0.5 * (R - L - T + B), 0.0, 0.0, 1.0);
      }`);

    const vortP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; in vec2 vL; in vec2 vR; in vec2 vT; in vec2 vB; out vec4 fragColor;
      uniform sampler2D uVelocity; uniform sampler2D uCurl; uniform float curl; uniform float dt;
      void main() {
        float L = texture(uCurl, vL).x, R = texture(uCurl, vR).x;
        float T = texture(uCurl, vT).x, B = texture(uCurl, vB).x, C = texture(uCurl, vUv).x;
        vec2 f = 0.5 * vec2(abs(T) - abs(B), abs(R) - abs(L));
        f /= length(f) + 0.0001; f *= curl * C; f.y *= -1.0;
        fragColor = vec4(texture(uVelocity, vUv).xy + f * dt, 0.0, 1.0);
      }`);

    const pressP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; in vec2 vL; in vec2 vR; in vec2 vT; in vec2 vB; out vec4 fragColor;
      uniform sampler2D uPressure; uniform sampler2D uDivergence;
      void main() {
        float L = texture(uPressure, vL).x, R = texture(uPressure, vR).x;
        float T = texture(uPressure, vT).x, B = texture(uPressure, vB).x;
        float d = texture(uDivergence, vUv).x;
        fragColor = vec4((L + R + B + T - d) * 0.25, 0.0, 0.0, 1.0);
      }`);

    const gradP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; in vec2 vL; in vec2 vR; in vec2 vT; in vec2 vB; out vec4 fragColor;
      uniform sampler2D uPressure; uniform sampler2D uVelocity;
      void main() {
        float L = texture(uPressure, vL).x, R = texture(uPressure, vR).x;
        float T = texture(uPressure, vT).x, B = texture(uPressure, vB).x;
        vec2 v = texture(uVelocity, vUv).xy; v.xy -= vec2(R - L, T - B);
        fragColor = vec4(v, 0.0, 1.0);
      }`);

    const clearP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; out vec4 fragColor;
      uniform sampler2D uTexture; uniform float value;
      void main() { fragColor = value * texture(uTexture, vUv); }`);

    const dispP = makeProg(baseV, `#version 300 es
      precision highp float; in vec2 vUv; in vec2 vL; in vec2 vR; in vec2 vT; in vec2 vB; out vec4 fragColor;
      uniform sampler2D uTexture;
      void main() {
        vec3 c = texture(uTexture, vUv).rgb;
        float dx = length(texture(uTexture, vR).rgb) - length(texture(uTexture, vL).rgb);
        float dy = length(texture(uTexture, vT).rgb) - length(texture(uTexture, vB).rgb);
        vec3 n = normalize(vec3(dx, dy, 0.06));
        c *= clamp(dot(n, normalize(vec3(0.25, 0.35, 1.0))) + 0.65, 0.72, 1.25);
        vec3 bg = vec3(0.052, 0.038, 0.039);
        fragColor = vec4(bg + (1.0 - exp(-c * 1.45)), 1.0);
      }`);

    if (!splatP || !advP || !divP || !curlP || !vortP || !pressP || !gradP || !clearP || !dispP) return null;

    const qb = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, qb);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1,-1,1,1,1,1,-1]), gl.STATIC_DRAW);
    const eb = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, eb);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array([0,1,2,0,2,3]), gl.STATIC_DRAW);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.enableVertexAttribArray(0);

    function createFBO(w, h, intFmt, fmt) {
      gl.activeTexture(gl.TEXTURE0);
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texImage2D(gl.TEXTURE_2D, 0, intFmt, w, h, 0, fmt, gl.HALF_FLOAT, null);
      const fbo = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
      if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) return null;
      gl.viewport(0, 0, w, h); gl.clear(gl.COLOR_BUFFER_BIT);
      return {
        texture: tex, fbo, width: w, height: h,
        attach(id) { gl.activeTexture(gl.TEXTURE0 + id); gl.bindTexture(gl.TEXTURE_2D, tex); return id; }
      };
    }

    function createDouble(w, h, intFmt, fmt) {
      const a = createFBO(w, h, intFmt, fmt), b = createFBO(w, h, intFmt, fmt);
      if (!a || !b) return null;
      return { width: w, height: h, read: a, write: b, swap() { const t = this.read; this.read = this.write; this.write = t; } };
    }

    function resizeCanvas() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(2, Math.floor(canvas.clientWidth * dpr));
      const h = Math.max(2, Math.floor(canvas.clientHeight * dpr));
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    }
    resizeCanvas();

    function getDims(base) {
      const asp = canvas.width / Math.max(1, canvas.height);
      return asp > 1 ? { w: Math.round(base * asp), h: base } : { w: base, h: Math.round(base / Math.max(0.25, asp)) };
    }

    const sd = getDims(SIM_RES), dd = getDims(DYE_RES);
    const vel = createDouble(sd.w, sd.h, gl.RG16F, gl.RG);
    const dye = createDouble(dd.w, dd.h, gl.RGBA16F, gl.RGBA);
    const div = createFBO(sd.w, sd.h, gl.R16F, gl.RED);
    const curl = createFBO(sd.w, sd.h, gl.R16F, gl.RED);
    const pres = createDouble(sd.w, sd.h, gl.R16F, gl.RED);
    if (!vel || !dye || !div || !curl || !pres) return null;

    function blit(t) {
      if (!t) { gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight); gl.bindFramebuffer(gl.FRAMEBUFFER, null); }
      else { gl.viewport(0, 0, t.width, t.height); gl.bindFramebuffer(gl.FRAMEBUFFER, t.fbo); }
      gl.drawElements(gl.TRIANGLES, 6, gl.UNSIGNED_SHORT, 0);
    }

    function splat(x, y, dx, dy, col, rad) {
      gl.useProgram(splatP.p);
      gl.uniform1i(splatP.u.uTarget, vel.read.attach(0));
      gl.uniform1f(splatP.u.aspectRatio, canvas.width / Math.max(1, canvas.height));
      gl.uniform2f(splatP.u.point, x, y);
      gl.uniform3f(splatP.u.color, dx, dy, 0.0);
      gl.uniform1f(splatP.u.radius, rad || 0.0028);
      blit(vel.write); vel.swap();

      gl.uniform1i(splatP.u.uTarget, dye.read.attach(0));
      gl.uniform3f(splatP.u.color, col[0], col[1], col[2]);
      blit(dye.write); dye.swap();
    }

    for (let i = 0; i < 7; i++) {
      const a = (i / 7) * Math.PI * 2 + 0.4;
      splat(0.5 + Math.cos(a) * 0.22, 0.5 + Math.sin(a) * 0.22, -Math.sin(a) * 420, Math.cos(a) * 420, randColor(0.42), 0.0042);
    }

    let px = 0.5, py = 0.5, hasP = false, activeCol = randColor(0.32), lastMove = 0;
    function inject(cx, cy, boost) {
      const r = canvas.getBoundingClientRect();
      const nx = (cx - r.left) / Math.max(1, r.width);
      const ny = 1.0 - (cy - r.top) / Math.max(1, r.height);
      if (!hasP) { px = nx; py = ny; hasP = true; return; }
      const dx = (nx - px) * 5200 * boost, dy = (ny - py) * 5200 * boost;
      px = nx; py = ny; lastMove = performance.now();
      if (Math.hypot(dx, dy) > 2) {
        if (Math.random() < 0.09) activeCol = randColor(0.32);
        splat(nx, ny, dx, dy, activeCol, 0.0026);
      }
    }

    const onMM = (e) => inject(e.clientX, e.clientY, 1);
    const onMD = (e) => {
      activeCol = randColor(0.45);
      const r = canvas.getBoundingClientRect();
      const nx = (e.clientX - r.left) / Math.max(1, r.width);
      const ny = 1.0 - (e.clientY - r.top) / Math.max(1, r.height);
      for (let i = 0; i < 4; i++) {
        const a = (i / 4) * Math.PI * 2 + Math.random();
        splat(nx, ny, Math.cos(a) * 380, Math.sin(a) * 380, randColor(0.45), 0.004);
      }
    };
    const onTS = (e) => {
      if (e.touches.length) {
        const t = e.touches[0], r = canvas.getBoundingClientRect();
        px = (t.clientX - r.left) / Math.max(1, r.width);
        py = 1.0 - (t.clientY - r.top) / Math.max(1, r.height);
        hasP = true; activeCol = randColor(0.38);
      }
    };
    const onTM = (e) => { if (e.touches.length) inject(e.touches[0].clientX, e.touches[0].clientY, 1.3); };

    window.addEventListener("mousemove", onMM);
    canvas.addEventListener("mousedown", onMD);
    canvas.addEventListener("touchstart", onTS, { passive: true });
    canvas.addEventListener("touchmove", onTM, { passive: true });
    window.addEventListener("resize", resizeCanvas);

    let raf = 0, lastT = performance.now(), orbit = 0;
    function step(now) {
      const dt = Math.min((now - lastT) / 1000, 0.0167);
      lastT = now; resizeCanvas();
      orbit += dt * 0.72;
      if (now - lastMove > 1400) {
        splat(0.5 + Math.cos(orbit) * 0.27, 0.5 + Math.sin(orbit * 1.3) * 0.22, -Math.sin(orbit) * 165, Math.cos(orbit * 1.3) * 165, [0.18, 0.032, 0.038], 0.0024);
        splat(0.5 + Math.cos(orbit + Math.PI) * 0.27, 0.5 + Math.sin((orbit + Math.PI) * 1.3) * 0.22, -Math.sin(orbit + Math.PI) * 165, Math.cos((orbit + Math.PI) * 1.3) * 165, [0.22, 0.095, 0.026], 0.0024);
      }
      const tx = 1.0 / vel.width, ty = 1.0 / vel.height;
      gl.useProgram(curlP.p); gl.uniform2f(curlP.u.texelSize, tx, ty); gl.uniform1i(curlP.u.uVelocity, vel.read.attach(0)); blit(curl);
      gl.useProgram(vortP.p); gl.uniform2f(vortP.u.texelSize, tx, ty); gl.uniform1i(vortP.u.uVelocity, vel.read.attach(0)); gl.uniform1i(vortP.u.uCurl, curl.attach(1)); gl.uniform1f(vortP.u.curl, 28); gl.uniform1f(vortP.u.dt, dt); blit(vel.write); vel.swap();
      gl.useProgram(divP.p); gl.uniform2f(divP.u.texelSize, tx, ty); gl.uniform1i(divP.u.uVelocity, vel.read.attach(0)); blit(div);
      gl.useProgram(clearP.p); gl.uniform1i(clearP.u.uTexture, pres.read.attach(0)); gl.uniform1f(clearP.u.value, 0.8); blit(pres.write); pres.swap();
      gl.useProgram(pressP.p); gl.uniform2f(pressP.u.texelSize, tx, ty); gl.uniform1i(pressP.u.uDivergence, div.attach(0));
      for (let i = 0; i < PRESS_ITERS; i++) { gl.uniform1i(pressP.u.uPressure, pres.read.attach(1)); blit(pres.write); pres.swap(); }
      gl.useProgram(gradP.p); gl.uniform2f(gradP.u.texelSize, tx, ty); gl.uniform1i(gradP.u.uPressure, pres.read.attach(0)); gl.uniform1i(gradP.u.uVelocity, vel.read.attach(1)); blit(vel.write); vel.swap();
      gl.useProgram(advP.p); gl.uniform2f(advP.u.texelSize, tx, ty); gl.uniform1i(advP.u.uVelocity, vel.read.attach(0)); gl.uniform1i(advP.u.uSource, vel.read.attach(0)); gl.uniform1f(advP.u.dt, dt); gl.uniform1f(advP.u.dissipation, 0.985); blit(vel.write); vel.swap();
      gl.uniform2f(advP.u.texelSize, 1.0 / dye.width, 1.0 / dye.height); gl.uniform1i(advP.u.uVelocity, vel.read.attach(0)); gl.uniform1i(advP.u.uSource, dye.read.attach(1)); gl.uniform1f(advP.u.dissipation, 0.982); blit(dye.write); dye.swap();
      gl.useProgram(dispP.p); gl.uniform2f(dispP.u.texelSize, 1.0 / Math.max(1, canvas.width), 1.0 / Math.max(1, canvas.height)); gl.uniform1i(dispP.u.uTexture, dye.read.attach(0)); blit(null);
      raf = requestAnimationFrame(step);
    }
    raf = requestAnimationFrame(step);

    return function() {
      cancelAnimationFrame(raf);
      window.removeEventListener("mousemove", onMM);
      canvas.removeEventListener("mousedown", onMD);
      canvas.removeEventListener("touchstart", onTS);
      canvas.removeEventListener("touchmove", onTM);
      window.removeEventListener("resize", resizeCanvas);
    };
  }

  window.startAxitexFluid = function(canvas) {
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const gl = canvas.getContext("webgl2", { alpha: false, depth: false, stencil: false, antialias: false });
    if (gl && !reduced && gl.getExtension("EXT_color_buffer_float")) {
      const stop = tryWebGL2(gl, canvas, Boolean(gl.getExtension("OES_texture_float_linear")));
      if (stop) return stop;
    }
    return start2DFallback(canvas, reduced);
  };
})();
"""
