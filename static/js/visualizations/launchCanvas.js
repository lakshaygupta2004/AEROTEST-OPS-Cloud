/**
 * AEROTEST OPS — Interactive 3D Geometric Manifold Canvas (Launch Gate V3)
 * Morphs across three storytelling stages:
 *   Stage 0: Intent Ingestion (dispersed orbital particles -> hexagonal receiver)
 *   Stage 1: Autonomous Synthesis (dual counter-rotating geodesic prisms & active data edges)
 *   Stage 2: Verified Evidence (locked crystalline core & synchronized 6-agent lattice)
 * Zero external dependencies; DPR-capped; pauses on hidden tab; instant static reduced-motion fallback.
 */

export function mountLaunchCanvas(canvas, { quality = 'high', reducedMotion = false, initialStage = 0 } = {}) {
  if (!canvas) return { dispose: () => {}, setStage: () => {} };
  const ctx = canvas.getContext('2d');
  if (!ctx) return { dispose: () => {}, setStage: () => {} };

  let rafId = null;
  let disposed = false;
  let paused = document.hidden;
  let width = 0;
  let height = 0;
  let mouseX = 0;
  let mouseY = 0;
  let smoothMouseX = 0;
  let smoothMouseY = 0;
  let t = 0;
  let targetStage = initialStage;
  let smoothStage = initialStage;

  const dprCap = quality === 'balanced' ? 1.25 : 1.75;

  const AGENT_LABELS = ['A01 STORY', 'A02 DESIGN', 'A03 CODE', 'A04 EXEC', 'A05 REPORT', 'A06 DEFECT'];
  const AGENT_COLORS = ['#14B8A6', '#38BDF8', '#6366F1', '#10B981', '#F59E0B', '#F43F5E'];

  const hexVertices = Array.from({ length: 6 }, (_, i) => {
    const a = (i / 6) * Math.PI * 2 - Math.PI / 2;
    return {
      x: Math.cos(a) * 1.18,
      y: Math.sin(a) * 0.96,
      z: i % 2 === 0 ? 0.36 : -0.36,
      label: AGENT_LABELS[i],
      color: AGENT_COLORS[i],
    };
  });

  const innerVertices = Array.from({ length: 6 }, (_, i) => {
    const a = (i / 6) * Math.PI * 2 - Math.PI / 6;
    return {
      x: Math.cos(a) * 0.58,
      y: Math.sin(a) * 0.54,
      z: i % 2 === 0 ? -0.46 : 0.46,
    };
  });

  const particleCount = quality === 'off' ? 0 : quality === 'balanced' ? 54 : 96;
  const particles = Array.from({ length: particleCount }, (_, i) => {
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);
    const r = 1.45 + Math.random() * 1.2;
    return {
      x: r * Math.sin(phi) * Math.cos(theta),
      y: r * Math.sin(phi) * Math.sin(theta),
      z: r * Math.cos(phi),
      size: 1.2 + (i % 3) * 0.7,
      hue: AGENT_COLORS[i % AGENT_COLORS.length],
    };
  });

  function resize() {
    const rect = canvas.getBoundingClientRect();
    width = Math.max(320, rect.width || window.innerWidth);
    height = Math.max(320, rect.height || window.innerHeight);
    const dpr = Math.min(window.devicePixelRatio || 1, dprCap);
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function rotatePoint(p, rx, ry) {
    const cosY = Math.cos(ry);
    const sinY = Math.sin(ry);
    const x1 = p.x * cosY - p.z * sinY;
    const z1 = p.x * sinY + p.z * cosY;
    const cosX = Math.cos(rx);
    const sinX = Math.sin(rx);
    const y2 = p.y * cosX - z1 * sinX;
    const z2 = p.y * sinX + z1 * cosX;
    return { x: x1, y: y2, z: z2 };
  }

  function project(p, cx, cy, scale) {
    const fov = 4.3;
    const depth = fov / (fov + p.z + 1.4);
    return { x: cx + p.x * scale * depth, y: cy + p.y * scale * depth, depth, z: p.z };
  }

  function drawFrame() {
    ctx.clearRect(0, 0, width, height);
    smoothStage += (targetStage - smoothStage) * 0.06;

    // Subtle spatial drafting grid
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.045)';
    ctx.lineWidth = 1;
    const step = 48;
    for (let x = (t * 5) % step; x < width; x += step) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
    }
    for (let y = (t * 3) % step; y < height; y += step) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke();
    }

    const cx = width > 740 ? width * 0.74 : width * 0.5;
    const cy = width > 740 ? height * 0.48 : height * 0.24;
    const scale = Math.min(width, height) * (width > 960 ? 0.25 : width > 740 ? 0.19 : 0.15);

    smoothMouseX += (mouseX - smoothMouseX) * 0.06;
    smoothMouseY += (mouseY - smoothMouseY) * 0.06;

    const ry = t * (0.28 + smoothStage * 0.06) + smoothMouseX * 0.52;
    const rx = Math.sin(t * 0.21) * 0.26 + smoothMouseY * 0.36;

    // Concentric orbital telemetry ring
    ctx.save();
    ctx.strokeStyle = 'rgba(20, 184, 166, 0.12)';
    ctx.setLineDash([4, 8]);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.ellipse(cx, cy, scale * 1.42, scale * 0.68, -0.22 + smoothMouseX * 0.08, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    // Particle field converges tighter as stage approaches 2 (Verified Evidence)
    const tighten = 1 - smoothStage * 0.24;
    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      const scaledP = { x: p.x * tighten, y: p.y * tighten, z: p.z * tighten };
      const rp = rotatePoint(scaledP, rx * 0.55, ry * 0.75 + i * 0.014);
      const pr = project(rp, cx, cy, scale);
      ctx.fillStyle = p.hue;
      ctx.globalAlpha = Math.max(0.08, Math.min(0.68, pr.depth * 0.48));
      ctx.beginPath();
      ctx.arc(pr.x, pr.y, p.size * pr.depth, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;

    const outerProj = hexVertices.map((v) => ({
      ...v,
      ...project(rotatePoint(v, rx, ry), cx, cy, scale),
    }));
    const innerProj = innerVertices.map((v) =>
      project(rotatePoint(v, -rx * 0.85, -ry * 1.25), cx, cy, scale)
    );
    const centerProj = project({ x: 0, y: 0, z: 0 }, cx, cy, scale);

    for (let i = 0; i < 6; i++) {
      const a = outerProj[i];
      const b = outerProj[(i + 1) % 6];
      const inn = innerProj[i];

      const grad = ctx.createLinearGradient(a.x, a.y, b.x, b.y);
      grad.addColorStop(0, a.color);
      grad.addColorStop(1, b.color);

      ctx.strokeStyle = grad;
      ctx.globalAlpha = 0.55 + smoothStage * 0.16;
      ctx.lineWidth = 1.65;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();

      ctx.strokeStyle = 'rgba(148, 163, 184, 0.25)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(inn.x, inn.y);
      ctx.lineTo(centerProj.x, centerProj.y);
      ctx.stroke();

      if (!reducedMotion && quality !== 'off') {
        const pulse = (t * 0.52 + i * 0.17) % 1;
        const px = a.x + (b.x - a.x) * pulse;
        const py = a.y + (b.y - a.y) * pulse;
        ctx.fillStyle = '#F8FAFC';
        ctx.globalAlpha = 0.9;
        ctx.beginPath();
        ctx.arc(px, py, 2.3, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Inner verification prism
    ctx.strokeStyle = smoothStage > 1.4 ? 'rgba(16, 185, 129, 0.65)' : 'rgba(20, 184, 166, 0.45)';
    ctx.globalAlpha = 0.72;
    ctx.lineWidth = 1.3;
    ctx.beginPath();
    innerProj.forEach((p, idx) => (idx === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
    ctx.closePath();
    ctx.stroke();
    ctx.globalAlpha = 1;

    // Core verified crystal
    ctx.save();
    ctx.translate(centerProj.x, centerProj.y);
    ctx.rotate(t * 0.45);
    const coreRadius = 16 + smoothStage * 3.5;
    ctx.fillStyle = smoothStage > 1.4 ? 'rgba(16, 185, 129, 0.24)' : 'rgba(20, 184, 166, 0.18)';
    ctx.strokeStyle = smoothStage > 1.4 ? '#34D399' : '#2DD4BF';
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.moveTo(0, -coreRadius);
    ctx.lineTo(coreRadius * 0.78, 0);
    ctx.lineTo(0, coreRadius);
    ctx.lineTo(-coreRadius * 0.78, 0);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // Agent vertices with telemetry callouts
    outerProj.forEach((v) => {
      ctx.fillStyle = v.color;
      ctx.beginPath();
      ctx.arc(v.x, v.y, 4.6 * v.depth, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = 'rgba(248, 250, 252, 0.48)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(v.x, v.y, 8.8 * v.depth, 0, Math.PI * 2);
      ctx.stroke();

      ctx.font = '600 10px "Cascadia Mono", Consolas, monospace';
      ctx.fillStyle = 'rgba(226, 232, 240, 0.88)';
      ctx.fillText(v.label, v.x + 12, v.y + 3);
    });
  }

  function loop() {
    if (disposed) return;
    if (!paused) {
      t += 0.014;
      drawFrame();
    }
    rafId = requestAnimationFrame(loop);
  }

  const onMouseMove = (e) => {
    mouseX = (e.clientX / Math.max(1, width) - 0.5) * 2;
    mouseY = (e.clientY / Math.max(1, height) - 0.5) * 2;
  };
  const onVisChange = () => {
    paused = document.hidden;
  };

  resize();
  window.addEventListener('resize', resize);
  window.addEventListener('mousemove', onMouseMove, { passive: true });
  document.addEventListener('visibilitychange', onVisChange);

  if (reducedMotion || quality === 'off') {
    t = 0.6;
    drawFrame();
  } else {
    loop();
  }

  return {
    setStage(stageIdx) {
      targetStage = stageIdx;
      if (reducedMotion || quality === 'off') {
        smoothStage = stageIdx;
        drawFrame();
      }
    },
    dispose() {
      disposed = true;
      if (rafId) cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
      window.removeEventListener('mousemove', onMouseMove);
      document.removeEventListener('visibilitychange', onVisChange);
    },
  };
}
