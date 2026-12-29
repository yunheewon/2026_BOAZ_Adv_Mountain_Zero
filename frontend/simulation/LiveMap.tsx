import { memo } from 'react'
import { useElementSize } from '../src/hooks/useElementSize'
import { ElementView } from '../src/pages/layout/ElementView'
import type { LiveResult } from './api'
import type { LayoutElement, Workspace } from '../src/types'
import '../src/pages/layout/layout.css'
import './live.css'

const ignore = () => undefined
const readOnly = { selected: false, onBodyDown: ignore, onHandleDown: ignore, onRotateDown: ignore }

const FixedLayer = memo(function FixedLayer({ elements, result, scale }: {
  elements: LayoutElement[]; result: LiveResult; scale: number
}) {
  return elements.filter(el => !Object.hasOwn(result.tracks, el.id)).map(el =>
    <ElementView key={el.id} el={el} scale={scale} {...readOnly} />)
})

export function LiveMap({ workspace, result, time, routeId }: {
  workspace: Workspace; result: LiveResult; time?: number; routeId?: string
}) {
  const [ref, size] = useElementSize<HTMLDivElement>()
  const { widthM, heightM } = workspace.plan
  const scale = size.width / widthM
  const frame = (time ?? 0) / result.dt
  const i = Math.floor(frame)
  const route = routeId && result.routes[routeId]?.findLast(r => r.at <= (time ?? 0))
  const end = route && route.points[route.points.length - 1]
  return (
    <div ref={ref} className="live-map" style={{ backgroundSize: scale * 2 + 'px ' + scale * 2 + 'px' }}>
      <FixedLayer elements={workspace.elements} result={result} scale={scale} />
      {route && end && scale > 0 && (
        <svg viewBox={`0 0 ${widthM} ${heightM}`} className="live-route">
          <polyline points={route.points.map(p => p.join(',')).join(' ')} fill="none" stroke="#087fd3"
            strokeWidth={2.5 / scale} strokeDasharray={`${6 / scale} ${3 / scale}`} />
          <circle cx={end[0]} cy={end[1]} r={5 / scale} fill="#087fd3" stroke="white" strokeWidth={1.5 / scale} />
        </svg>
      )}
      {time !== undefined && workspace.elements.map(el => {
        if (!Object.hasOwn(result.tracks, el.id)) return null
        const track = result.tracks[el.id]
        const [x, y, angle] = track[i]
        const [nx, ny, nextAngle] = track[i + 1] ?? track[i]
        const cx = x + (nx - x) * (frame - i)
        const cy = y + (ny - y) * (frame - i)
        const moving = { ...el, x: cx - el.w / 2, y: cy - el.h / 2, rotation: frame === i ? angle : nextAngle }
        return (
          <div key={el.id} className="live-mover" data-agent={el.id}>
            <ElementView el={moving} scale={scale} {...readOnly} />
            <span className={'live-name' + (el.id === routeId ? ' active' : '')}
              style={{ left: cx * scale, top: (cy - el.h / 2) * scale }}>{el.label}</span>
          </div>
        )
      })}
    </div>
  )
}
