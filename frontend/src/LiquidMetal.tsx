import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { liquidMetalFragmentShader, ShaderMount } from '@paper-design/shaders'

// Chrome stripes from @paper-design/shaders' liquid-metal shader, tinted slightly violet.
const UNIFORMS = {
  u_colorBack: [0, 0, 0, 0], u_colorTint: [0.56, 0.42, 1, 0.45],
  u_repetition: 4, u_softness: 0.5, u_shiftRed: 0.3, u_shiftBlue: 0.3, u_distortion: 0.1, u_contour: 0,
  u_angle: 45, u_shape: 0, u_isImage: false,
  u_fit: 0, u_scale: 1, u_rotation: 0, u_originX: 0.5, u_originY: 0.5, u_offsetX: 0.1, u_offsetY: -0.1,
  u_worldWidth: 0, u_worldHeight: 0,
}

/**
 * Wraps a card and draws a liquid-metal ring around its edge on hover or keyboard focus.
 * The WebGL shader exists only while the ring is visible, so a grid of cards never holds
 * more than one or two WebGL contexts.
 */
export function LiquidMetalHover({ children, className = '' }: { children: ReactNode; className?: string }) {
  const ring = useRef<HTMLDivElement>(null)
  const mount = useRef<ShaderMount | null>(null)
  const [active, setActive] = useState(false)

  useEffect(() => {
    if (active && ring.current && !mount.current) {
      try {
        mount.current = new ShaderMount(ring.current, liquidMetalFragmentShader, UNIFORMS as never, undefined, 0.8, 0, 1)
      } catch {
        mount.current = null   // No WebGL: the card keeps its plain border.
      }
    }
    if (active) return
    const timer = setTimeout(() => { mount.current?.dispose(); mount.current = null }, 450)
    return () => clearTimeout(timer)
  }, [active])

  useEffect(() => () => { mount.current?.dispose(); mount.current = null }, [])

  return (
    <div className={'liquid ' + (active ? 'is-active ' : '') + className}
      onPointerEnter={() => setActive(true)} onPointerLeave={() => setActive(false)}
      onFocus={() => setActive(true)} onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setActive(false) }}>
      {children}
      <div className="liquid-ring" ref={ring} aria-hidden="true" />
    </div>
  )
}
