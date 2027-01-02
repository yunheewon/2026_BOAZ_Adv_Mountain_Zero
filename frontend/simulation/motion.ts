import { createElement as createOriginal } from '../src/pages/layout/geometry'
import type { LayoutElement } from '../src/types'
export { normDeg, round1 } from '../src/pages/layout/geometry'

export type MotionElement = LayoutElement & {
  accelerationMps2?: number
  decelerationMps2?: number
}

export function speedKmh(el: LayoutElement) {
  const defaults: Record<string, number> = { forklift: 3.6, worker: 4.68, agv: 4 }
  return el.maxSpeedKmh ?? defaults[el.type] ?? 8
}

// Only the simulation build binds the layout page to this factory.
export const createElement: typeof createOriginal = (...args) => withMotionDefaults(createOriginal(...args))

export function withMotionDefaults(el: LayoutElement): MotionElement {
  if (el.type !== 'forklift' && el.type !== 'worker') return el
  const worker = el.type === 'worker'
  const w = worker ? 0.5 : 3.226
  const h = worker ? 0.5 : 1.2
  return {
    ...el, x: el.x + (el.w - w) / 2, y: el.y + (el.h - h) / 2, w, h,
    maxSpeedKmh: worker ? 4.68 : 3.6,
    accelerationMps2: worker ? 0.65 : 1,
    decelerationMps2: 1,
    route: '자동 지정',
  }
}
