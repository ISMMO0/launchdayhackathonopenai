import { useEffect, useRef } from 'react'

export type Stage = 'idle' | 'scout' | 'research' | 'analysis' | 'done' | 'failed'

// Violet, amber, teal, magenta, blue, bone. Scout = blue, Researchers = violet, Analyst = teal.
const COLORS = ['#8052ff', '#ffb829', '#2ed3b7', '#e255c9', '#4c8dff', '#ece8ff']
const AGENT_COLOR: Partial<Record<Stage, number>> = { scout: 4, research: 0, analysis: 2 }
const FULL = { brain: 2600, ambient: 340, nerves: 900, pulses: 46 }
const LITE = { brain: 900, ambient: 70, nerves: 320, pulses: 10 }
const ALPHAS = [0.28, 0.55, 0.95]

function random(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function unit(r: () => number) {
  const u = r() * 2 - 1, theta = r() * Math.PI * 2, s = Math.sqrt(1 - u * u)
  return [s * Math.cos(theta), u, s * Math.sin(theta)]
}

// Object space: x across the hemispheres, y up, z towards the forehead.
function brainPoint(r: () => number): [number, number, number] | null {
  const region = r()
  if (region < 0.82) {
    const [dx, dy, dz] = unit(r)
    const fold = Math.sin(dx * 9 + Math.sin(dz * 6) * 1.6) * Math.cos(dy * 8 + dz * 5) + 0.5 * Math.sin(dz * 13 + dy * 4)
    const band = Math.abs(Math.sin(fold * 3.1))
    if (r() > 0.12 + 0.88 * band ** 4) return null
    const shell = r() < 0.88 ? 0.95 + r() * 0.05 : 0.4 + r() * 0.5
    const radius = shell * (1 + 0.04 * fold)
    let x = dx * radius * 0.9, y = dy * radius * 0.74
    const z = dz * radius * 1.14
    const side = Math.sign(x) || 1
    x = side * (Math.abs(x) * 0.9 + 0.075)
    y -= 0.1 * Math.exp(-(x * x) / 0.03) * Math.max(0, y)
    if (y < -0.24) y = -0.24 + (y + 0.24) * 0.55
    if (y < 0 && z > -0.25 && z < 0.65) y -= 0.13 * Math.abs(dx)
    return [x, y + 0.1, z]
  }
  if (region < 0.94) {
    const [dx, dy, dz] = unit(r)
    if (dy > 0.35 || r() > 0.45 + 0.55 * Math.abs(Math.sin(dy * 24))) return null
    return [dx * 0.52, -0.38 + dy * 0.27, -0.78 + dz * 0.33]
  }
  const depth = r(), angle = r() * Math.PI * 2, radius = 0.13 * (1 - depth * 0.3)
  return [Math.cos(angle) * radius, -0.32 - depth * 0.62, -0.32 - depth * 0.12 + Math.sin(angle) * radius]
}

/**
 * The brain as a static logo: the same shape and colours as the animated brain, sampled once and projected
 * in its resting side view onto a `size` x `size` box. Back particles first, so front ones draw on top.
 */
export function brainMark(count = 340, size = 32) {
  const r = random(7)
  const yaw = -1.25, pitch = 0.16
  const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch)
  const marks = []
  while (marks.length < count) {
    const p = brainPoint(r)
    if (!p) continue
    const [x, y, z] = p
    const rx = x * cy - z * sy, rz0 = x * sy + z * cy
    const ry = y * cp - rz0 * sp, rz = y * sp + rz0 * cp
    const pick = r(), front = (z + 1.2) / 2.4
    const color = pick < 0.1 ? 5 : pick < 0.24 ? 4 : pick < 0.36 ? 3 : pick < 0.5 ? 2 : r() < front * 0.75 ? 1 : 0
    marks.push({ x: size / 2 + rx * size * 0.4, y: size * 0.47 - ry * size * 0.4, depth: rz, color: COLORS[color],
      angle: r() * Math.PI * 2 })
  }
  return marks.sort((a, b) => a.depth - b.depth).map(mark => {
    const s = 0.34 + (mark.depth + 1.3) * 0.12
    const points = [0, 2.094, 4.189].map(offset =>
      `${(mark.x + Math.cos(mark.angle + offset) * s).toFixed(2)},${(mark.y + Math.sin(mark.angle + offset) * s).toFixed(2)}`).join(' ')
    return { points, color: mark.color, opacity: Math.min(1, 0.35 + (mark.depth + 1.3) * 0.32) }
  })
}

function createScene({ brain: BRAIN, ambient: AMBIENT, nerves: NERVES, pulses: PULSES }: typeof FULL) {
  const r = random(17)
  const count = BRAIN + AMBIENT
  const home = new Float32Array(count * 3)
  const pos = new Float32Array(count * 3)
  const vel = new Float32Array(count * 3)
  const phase = new Float32Array(count)
  const speed = new Float32Array(count)
  const stiffness = new Float32Array(count)
  const size = new Float32Array(count)
  const color = new Uint8Array(count)
  const core = new Uint8Array(count)
  for (let i = 0; i < count; i++) {
    let p: [number, number, number] | null = null
    if (i < BRAIN) while (!p) p = brainPoint(r)
    else {
      const [dx, dy, dz] = unit(r), radius = 1.5 + r() * 1.9
      p = [dx * radius * 1.5, dy * radius * 0.75, dz * radius]
    }
    home.set(p, i * 3)
    pos.set(p, i * 3)
    phase[i] = r() * Math.PI * 2
    speed[i] = r()
    stiffness[i] = 5 + r() * 9
    size[i] = i < BRAIN ? 1.6 + r() * 1.5 : 1.2 + r() * 1.3
    core[i] = r() < 0.26 ? 1 : 0
    const front = (p[2] + 1.2) / 2.4, pick = r()
    color[i] = pick < 0.08 ? 5 : pick < 0.22 ? 4 : pick < 0.34 ? 3 : pick < 0.48 ? 2
      : r() < front * 0.75 ? 1 : 0
  }
  // Nerves join each sampled particle to its two nearest neighbours.
  const sample = Array.from({ length: NERVES }, () => Math.floor(r() * BRAIN))
  const nerves: number[] = []
  for (const a of sample) {
    let best = [-1, -1], dist = [Infinity, Infinity]
    for (const b of sample) {
      if (a === b) continue
      const dx = home[a * 3] - home[b * 3], dy = home[a * 3 + 1] - home[b * 3 + 1], dz = home[a * 3 + 2] - home[b * 3 + 2]
      const d = dx * dx + dy * dy + dz * dz
      if (d < dist[0]) { dist = [d, dist[0]]; best = [b, best[0]] } else if (d < dist[1]) { dist[1] = d; best[1] = b }
    }
    for (const b of best) if (b >= 0 && a < b) nerves.push(a, b)
  }
  const pulses = Array.from({ length: PULSES }, () => ({ nerve: Math.floor(r() * (nerves.length / 2)), t: r(), speed: 0.4 + r() * 0.8 }))
  const rings = Array.from({ length: 5 }, (_, k) => {
    const tilt = -0.9 + k * 0.45 + (r() - 0.5) * 0.2, turn = r() * Math.PI
    return { tilt, turn, radius: 1.22 + k * 0.13, dir: k % 2 ? 1 : -1 }
  })
  return { BRAIN, PULSES, count, home, pos, vel, phase, speed, stiffness, size, color, core, nerves, pulses, rings, r }
}

/** `frame` pins the brain's centre (fraction of height) and size (fraction of height) for small embeds. */
export function NeuralBrain({ stage, rings, frame, lite }: { stage: Stage; rings: number; frame?: { center: number; size: number }; lite?: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const stageRef = useRef(stage)
  const ringsRef = useRef(rings)
  const frameRef = useRef(frame)
  frameRef.current = frame
  stageRef.current = stage
  ringsRef.current = rings

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx) return
    const scene = createScene(lite ? LITE : FULL)
    const { BRAIN, PULSES } = scene
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)')
    const weights = { brain: 1, scout: 0, research: 0, analysis: 0 }
    const pointer = { x: 0, y: 0, tx: 0, ty: 0 }
    const screen = new Float32Array(scene.count * 4)
    let width = 0, height = 0, frame = 0, last = performance.now(), time = 0, spin = 0, flash = 0
    let visible = true, previous = stageRef.current

    function resize() {
      const rect = canvas!.getBoundingClientRect()
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      width = rect.width
      height = rect.height
      canvas!.width = Math.round(width * dpr)
      canvas!.height = Math.round(height * dpr)
      ctx!.setTransform(dpr, 0, 0, dpr, 0, 0)
    }

    function target(i: number, out: number[]) {
      const { home, phase, speed, core, color, rings } = scene
      const hx = home[i * 3], hy = home[i * 3 + 1], hz = home[i * 3 + 2], ph = phase[i], sp = speed[i]
      if (i >= BRAIN) {
        const a = time * 0.03 * (0.5 + sp)
        out[0] = hx * Math.cos(a) - hz * Math.sin(a)
        out[1] = hy + Math.sin(time * 0.2 + ph) * 0.05
        out[2] = hx * Math.sin(a) + hz * Math.cos(a)
        return
      }
      let x = 0, y = 0, z = 0, total = 0
      if (weights.brain > 0.001) {
        const breathe = 1 + 0.014 * Math.sin(time * 1.3 + ph)
        x += hx * breathe * weights.brain; y += hy * breathe * weights.brain; z += hz * breathe * weights.brain
        total += weights.brain
      }
      if (weights.scout > 0.001) {
        const w = weights.scout
        if (color[i] === 4 || sp < 0.22) {
          const a = ph + time * (0.35 + 0.5 * sp), radius = 1.45 + 0.7 * ((ph * 7) % 1)
          x += Math.cos(a) * radius * w; y += (hy * 0.5 + 0.3 * Math.sin(time * 0.8 + ph * 3)) * w; z += Math.sin(a) * radius * w
        } else {
          const loose = 1.05 + 0.03 * Math.sin(time * 2 + ph)
          x += hx * loose * w; y += hy * loose * w; z += hz * loose * w
        }
        total += w
      }
      if (weights.research > 0.001) {
        const w = weights.research
        if (core[i]) {
          x += hx * 0.5 * w; y += hy * 0.5 * w; z += hz * 0.5 * w
        } else {
          const ring = rings[i % Math.max(1, Math.min(5, ringsRef.current))]
          const a = ph + time * (0.45 + 0.55 * sp) * ring.dir
          const radius = ring.radius + 0.07 * Math.sin(ph * 5)
          const lx = Math.cos(a) * radius, ly = Math.sin(a * 3 + ph) * 0.045, lz = Math.sin(a) * radius
          const ct = Math.cos(ring.tilt), st = Math.sin(ring.tilt), cu = Math.cos(ring.turn), su = Math.sin(ring.turn)
          const ty = ly * ct - lz * st, tz = ly * st + lz * ct
          x += (lx * cu - tz * su) * w; y += ty * w; z += (lx * su + tz * cu) * w
        }
        total += w
      }
      if (weights.analysis > 0.001) {
        const w = weights.analysis, a = time * (0.9 + sp)
        const squeeze = 0.36 + 0.07 * Math.sin(time * 4.2 + ph) + (color[i] === 2 ? 0.12 : 0)
        x += (hx * Math.cos(a) - hz * Math.sin(a)) * squeeze * w
        y += hy * squeeze * w
        z += (hx * Math.sin(a) + hz * Math.cos(a)) * squeeze * w
        total += w
      }
      out[0] = x / total; out[1] = y / total; out[2] = z / total
    }

    function draw(now: number) {
      frame = requestAnimationFrame(draw)
      if (!visible || !width) return
      const slow = reduce.matches ? 0.3 : 1
      const dt = Math.min(0.04, (now - last) / 1000) * slow
      last = now
      time += dt
      const stage = stageRef.current
      if (stage !== previous) {
        if (stage === 'done') flash = 1
        previous = stage
      }
      flash = Math.max(0, flash - dt * 0.7)
      const goal = { brain: 0, scout: 0, research: 0, analysis: 0 }
      if (stage === 'scout' || stage === 'research' || stage === 'analysis') goal[stage] = 1
      else goal.brain = 1
      const ease = 1 - Math.exp(-dt * 1.8)
      for (const key of ['brain', 'scout', 'research', 'analysis'] as const) weights[key] += (goal[key] - weights[key]) * ease
      const motion = 1 - weights.brain
      // Spin while agents work, then settle back to the nearest side profile.
      if (motion > 0.15) spin += dt * motion * 0.36
      else spin += (Math.round(spin / (Math.PI * 2)) * Math.PI * 2 - spin) * (1 - Math.exp(-dt * 0.9))
      pointer.x += (pointer.tx - pointer.x) * 0.04
      pointer.y += (pointer.ty - pointer.y) * 0.04

      const yaw = -1.25 + 0.28 * Math.sin(time * 0.11) + spin + pointer.x * 0.35
      const pitch = 0.16 + pointer.y * 0.16
      const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch)
      const narrow = width < 700
      const fixed = frameRef.current
      const scale = fixed ? Math.min(width * (narrow ? 0.18 : 0.3), height * fixed.size) : Math.min(width * (narrow ? 0.34 : 0.27), height * 0.35)
      const centerX = width / 2, centerY = height * (fixed ? fixed.center : narrow ? 0.64 : 0.56), distance = 3.6
      const grain = Math.min(1.25, Math.max(0.65, scale / 240))
      const { pos, vel, stiffness, size, color, count } = scene
      const out = [0, 0, 0]
      for (let i = 0; i < count; i++) {
        target(i, out)
        const k = stiffness[i] * (i < BRAIN ? 1 : 0.4), damping = 2 * Math.sqrt(k) * 0.72
        for (let a = 0; a < 3; a++) {
          const j = i * 3 + a
          vel[j] += ((out[a] - pos[j]) * k - vel[j] * damping) * dt
          pos[j] += vel[j] * dt
        }
        const x = pos[i * 3], y = pos[i * 3 + 1], z = pos[i * 3 + 2]
        const rx = x * cy - z * sy, rz0 = x * sy + z * cy
        const ry = y * cp - rz0 * sp, rz = y * sp + rz0 * cp
        const perspective = Math.min(1.9, distance / Math.max(0.4, distance - rz))
        screen[i * 4] = centerX + rx * scale * perspective
        screen[i * 4 + 1] = centerY - ry * scale * perspective
        screen[i * 4 + 2] = size[i] * grain * perspective * (stage === 'failed' ? 0.85 : 1)
        const depth = (rz + 1.3) / 2.6
        const bright = i < BRAIN ? depth + flash * 0.6 + (AGENT_COLOR[stage] === color[i] ? 0.45 : 0) : depth * 0.35
        screen[i * 4 + 3] = bright > 0.72 ? 2 : bright > 0.38 ? 1 : 0
      }

      ctx!.globalCompositeOperation = 'destination-out'
      ctx!.fillStyle = `rgba(0,0,0,${reduce.matches ? 1 : 1 - 0.7 * motion})`
      ctx!.fillRect(0, 0, width, height)
      ctx!.globalCompositeOperation = 'lighter'

      const glow = ctx!.createRadialGradient(centerX, centerY, 0, centerX, centerY, scale * 1.6)
      const intensity = 0.05 + motion * 0.07 + flash * 0.1
      glow.addColorStop(0, `rgba(128,82,255,${intensity})`)
      glow.addColorStop(0.5, `rgba(255,184,41,${intensity * 0.25})`)
      glow.addColorStop(1, 'rgba(0,0,0,0)')
      ctx!.fillStyle = glow
      ctx!.fillRect(centerX - scale * 1.6, centerY - scale * 1.6, scale * 3.2, scale * 3.2)

      const { nerves, pulses } = scene
      const reach = scale * (0.32 + motion * 0.5)
      ctx!.lineWidth = 0.6
      ctx!.strokeStyle = `rgba(170,150,255,${0.1 + motion * 0.08})`
      ctx!.beginPath()
      for (let n = 0; n < nerves.length; n += 2) {
        const a = nerves[n] * 4, b = nerves[n + 1] * 4
        const dx = screen[a] - screen[b], dy = screen[a + 1] - screen[b + 1]
        if (dx * dx + dy * dy > reach * reach) continue
        ctx!.moveTo(screen[a], screen[a + 1])
        ctx!.lineTo(screen[b], screen[b + 1])
      }
      ctx!.stroke()

      for (let c = 0; c < COLORS.length; c++) {
        ctx!.strokeStyle = COLORS[c]
        for (let bucket = 0; bucket < 3; bucket++) {
          ctx!.globalAlpha = ALPHAS[bucket] * (stage === 'failed' ? 0.55 : 1)
          ctx!.lineWidth = bucket === 2 ? 1.1 : 0.9
          ctx!.beginPath()
          for (let i = 0; i < count; i++) {
            if (color[i] !== c || screen[i * 4 + 3] !== bucket) continue
            const x = screen[i * 4], y = screen[i * 4 + 1], s = screen[i * 4 + 2]
            const a = scene.phase[i] + time * (0.3 + scene.speed[i])
            ctx!.moveTo(x + Math.cos(a) * s, y + Math.sin(a) * s)
            ctx!.lineTo(x + Math.cos(a + 2.094) * s, y + Math.sin(a + 2.094) * s)
            ctx!.lineTo(x + Math.cos(a + 4.189) * s, y + Math.sin(a + 4.189) * s)
            ctx!.closePath()
          }
          ctx!.stroke()
        }
      }

      ctx!.globalAlpha = 1
      const active = Math.round(PULSES * (0.45 + motion * 0.55))
      for (let p = 0; p < active; p++) {
        const pulse = pulses[p]
        pulse.t += dt * pulse.speed * (1 + motion * 1.6)
        if (pulse.t >= 1) { pulse.t = 0; pulse.nerve = Math.floor(scene.r() * (nerves.length / 2)) }
        const a = nerves[pulse.nerve * 2] * 4, b = nerves[pulse.nerve * 2 + 1] * 4
        const x = screen[a] + (screen[b] - screen[a]) * pulse.t, y = screen[a + 1] + (screen[b + 1] - screen[a + 1]) * pulse.t
        const halo = ctx!.createRadialGradient(x, y, 0, x, y, 7)
        halo.addColorStop(0, 'rgba(255,214,140,0.9)')
        halo.addColorStop(1, 'rgba(255,184,41,0)')
        ctx!.fillStyle = halo
        ctx!.fillRect(x - 7, y - 7, 14, 14)
      }
      ctx!.globalCompositeOperation = 'source-over'
    }

    function move(event: PointerEvent) {
      pointer.tx = event.clientX / window.innerWidth * 2 - 1
      pointer.ty = event.clientY / window.innerHeight * 2 - 1
    }

    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(canvas)
    const seen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; last = performance.now() })
    seen.observe(canvas)
    window.addEventListener('pointermove', move)
    frame = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
      seen.disconnect()
      window.removeEventListener('pointermove', move)
    }
  }, [])

  return <canvas className="brain-canvas" ref={canvasRef} aria-hidden="true" />
}
