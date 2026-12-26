<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

interface Particle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
  alpha: number;
}

const props = defineProps<{ dark?: boolean }>();
const canvasRef = ref<HTMLCanvasElement | null>(null);

let ctx: CanvasRenderingContext2D | null = null;
let particles: Particle[] = [];
let rafId = 0;
let resizeRaf = 0;
let lastTime = 0;
let width = 0;
let height = 0;
let running = false;
let reduceMotion = false;
let hoverCapable = false;
let motionQuery: MediaQueryList | null = null;
let colorRgb = props.dark ? "132, 184, 255" : "56, 107, 243";
const pointer = { x: 0, y: 0, active: false };

watch(
  () => props.dark,
  dark => {
    colorRgb = dark ? "132, 184, 255" : "56, 107, 243";
  }
);

function createParticles() {
  const count = Math.max(14, Math.min(28, Math.round(width / 64)));
  const range = width * 0.62;
  particles = Array.from({ length: count }, () => ({
    x: Math.random() * range,
    y: Math.random() * height,
    vx: (Math.random() - 0.5) * 0.32,
    vy: (Math.random() - 0.5) * 0.32,
    r: 1.2 + Math.random() * 1.4,
    alpha: 0.25 + Math.random() * 0.3
  }));
}

function resize() {
  const canvas = canvasRef.value;
  if (!canvas) return;
  width = window.innerWidth;
  height = window.innerHeight;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  ctx = canvas.getContext("2d");
  ctx?.setTransform(dpr, 0, 0, dpr, 0, 0);
  createParticles();
}

function drawFrame(now: number) {
  if (!running || !ctx) return;
  const delta = Math.min(now - lastTime || 16, 32);
  lastTime = now;
  const step = delta / 16.67;
  const range = width * 0.62;
  ctx.clearRect(0, 0, width, height);

  for (const p of particles) {
    p.x += p.vx * step;
    p.y += p.vy * step;
    if (pointer.active) {
      const dx = p.x - pointer.x;
      const dy = p.y - pointer.y;
      const dist = Math.hypot(dx, dy);
      if (dist > 0.01 && dist < 96) {
        const force = (1 - dist / 96) * 0.4;
        p.x += (dx / dist) * force;
        p.y += (dy / dist) * force;
      }
    }
    if (p.x < 0) {
      p.x = 0;
      p.vx = Math.abs(p.vx);
    } else if (p.x > range) {
      p.x = range;
      p.vx = -Math.abs(p.vx);
    }
    if (p.y < 0) {
      p.y = 0;
      p.vy = Math.abs(p.vy);
    } else if (p.y > height) {
      p.y = height;
      p.vy = -Math.abs(p.vy);
    }
    ctx.beginPath();
    ctx.fillStyle = `rgba(${colorRgb}, ${p.alpha})`;
    ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
    ctx.fill();
  }

  for (let i = 0; i < particles.length; i++) {
    const a = particles[i];
    for (let j = i + 1; j < particles.length; j++) {
      const b = particles[j];
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      if (dist < 130) {
        ctx.beginPath();
        ctx.strokeStyle = `rgba(${colorRgb}, ${(1 - dist / 130) * 0.16})`;
        ctx.lineWidth = 1;
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
      }
    }
  }
  rafId = requestAnimationFrame(drawFrame);
}

function updateRunning() {
  const shouldRun =
    !reduceMotion && width > 968 && document.visibilityState === "visible";
  if (shouldRun && !running) {
    running = true;
    lastTime = performance.now();
    rafId = requestAnimationFrame(drawFrame);
  } else if (!shouldRun && running) {
    running = false;
    cancelAnimationFrame(rafId);
    ctx?.clearRect(0, 0, width, height);
  }
}

function handleResize() {
  if (resizeRaf) return;
  resizeRaf = requestAnimationFrame(() => {
    resizeRaf = 0;
    resize();
    updateRunning();
  });
}

function handleMotionChange(event: MediaQueryListEvent) {
  reduceMotion = event.matches;
  updateRunning();
}

function handleVisibility() {
  updateRunning();
}

function onPointerMove(event: PointerEvent) {
  if (event.pointerType !== "mouse" || !hoverCapable) return;
  pointer.x = event.clientX;
  pointer.y = event.clientY;
  pointer.active = true;
}

function onPointerLeave() {
  pointer.active = false;
}

onMounted(() => {
  const canvas = canvasRef.value;
  if (!canvas) return;
  motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  reduceMotion = motionQuery.matches;
  hoverCapable = window.matchMedia(
    "(hover: hover) and (pointer: fine)"
  ).matches;
  motionQuery.addEventListener("change", handleMotionChange);
  resize();
  updateRunning();
  window.addEventListener("resize", handleResize);
  document.addEventListener("visibilitychange", handleVisibility);
  if (hoverCapable) {
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    document.documentElement.addEventListener("pointerleave", onPointerLeave);
  }
});

onBeforeUnmount(() => {
  cancelAnimationFrame(rafId);
  cancelAnimationFrame(resizeRaf);
  motionQuery?.removeEventListener("change", handleMotionChange);
  window.removeEventListener("resize", handleResize);
  document.removeEventListener("visibilitychange", handleVisibility);
  window.removeEventListener("pointermove", onPointerMove);
  document.documentElement.removeEventListener("pointerleave", onPointerLeave);
  particles = [];
  ctx = null;
});
</script>

<template>
  <div class="login-backdrop" aria-hidden="true">
    <svg
      class="login-backdrop__waves"
      viewBox="0 0 1440 900"
      preserveAspectRatio="xMinYMid slice"
    >
      <defs>
        <linearGradient id="login-wave-far" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" class="login-stop-far-1" />
          <stop offset="1" class="login-stop-far-2" />
        </linearGradient>
        <linearGradient id="login-wave-mid" x1="0.1" y1="0" x2="0.8" y2="1">
          <stop offset="0" class="login-stop-mid-1" />
          <stop offset="1" class="login-stop-mid-2" />
        </linearGradient>
        <linearGradient id="login-wave-main" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" class="login-stop-main-1" />
          <stop offset="0.55" class="login-stop-main-2" />
          <stop offset="1" class="login-stop-main-3" />
        </linearGradient>
        <linearGradient id="login-wave-deep" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" class="login-stop-deep-1" />
          <stop offset="1" class="login-stop-deep-2" />
        </linearGradient>
        <radialGradient id="login-glow-a" cx="50%" cy="50%" r="50%">
          <stop offset="0" class="login-stop-glow-a" />
          <stop offset="1" class="login-stop-glow-end" />
        </radialGradient>
        <radialGradient id="login-glow-b" cx="50%" cy="50%" r="50%">
          <stop offset="0" class="login-stop-glow-b" />
          <stop offset="1" class="login-stop-glow-end" />
        </radialGradient>
      </defs>

      <circle
        class="login-aurora login-aurora--one"
        cx="240"
        cy="150"
        r="330"
        fill="url(#login-glow-a)"
      />
      <circle
        class="login-aurora login-aurora--two"
        cx="640"
        cy="780"
        r="360"
        fill="url(#login-glow-b)"
      />

      <g class="login-wave-group login-wave-group--far">
        <path
          d="M0 0 H470 C420 120 350 230 305 345 C262 455 310 560 425 640 C550 725 630 810 665 900 H0 Z"
          fill="url(#login-wave-far)"
        />
      </g>
      <g class="login-wave-group login-wave-group--mid">
        <path
          d="M0 0 H350 C300 130 240 240 205 365 C172 485 230 590 345 675 C460 760 530 830 560 900 H0 Z"
          fill="url(#login-wave-mid)"
        />
      </g>
      <g class="login-wave-group login-wave-group--main">
        <path
          d="M0 0 H230 C190 135 145 250 122 372 C100 495 155 600 265 690 C370 775 430 840 458 900 H0 Z"
          fill="url(#login-wave-main)"
        />
      </g>
      <g class="login-wave-group login-wave-group--deep">
        <path
          d="M0 0 H120 C102 140 78 262 64 385 C50 505 90 615 178 708 C250 785 300 842 326 900 H0 Z"
          fill="url(#login-wave-deep)"
        />
      </g>

      <g class="login-flow-lines">
        <path
          class="login-flow-line login-flow-line--one"
          d="M70 80 C190 210 230 330 195 470 C160 610 240 730 390 820"
        />
        <path
          class="login-flow-line login-flow-line--two"
          d="M210 40 C300 180 330 300 290 440 C255 565 320 690 470 780"
        />
        <path
          class="login-flow-line login-flow-line--three"
          d="M20 300 C120 380 170 480 150 610 C135 710 200 790 310 850"
        />
      </g>
      <g class="login-flow-nodes">
        <circle cx="195" cy="470" r="4" />
        <circle cx="290" cy="440" r="3.5" />
        <circle cx="150" cy="610" r="3" />
        <circle cx="390" cy="820" r="3" />
      </g>
    </svg>
    <canvas ref="canvasRef" class="login-backdrop__particles" />
  </div>
</template>
