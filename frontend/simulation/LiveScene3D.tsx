import { useEffect, useImperativeHandle, useRef, type Ref } from 'react'
import { RiskMarker } from '../src/components/RiskMarker'
import type { RiskEvent, Workspace } from '../src/types'
import type { LiveResult } from './api'
import { Warehouse3D, type Project, type Theme } from './scene3d/Warehouse3D'

export interface SceneHandle {
  focus(xM: number, yM: number): void
  zoom(factor: number): void
  rotate(): void
  reset(): void
}

/**
 * 시뮬레이션 재생 3D 화면.
 * three.js 장면(Warehouse3D)은 한 번만 만들고, 재생 시각 · 경로 · 마커만 바꿔 준다.
 * 이름표와 위험 마커는 HTML 이라 매 프레임 위치만 직접 옮긴다 (React 다시 그리기 없음).
 */
export function LiveScene3D({ workspace, result, time, routeId, markers, activeId, onMarker, theme, ref }: {
  workspace: Workspace
  result: LiveResult
  time: number
  routeId: string | null
  markers: RiskEvent[]
  activeId: string | null
  onMarker: (ev: RiskEvent) => void
  theme: Theme
  ref?: Ref<SceneHandle>
}) {
  const hostRef = useRef<HTMLDivElement>(null)
  const engineRef = useRef<Warehouse3D | null>(null)
  const labelRefs = useRef(new Map<string, HTMLElement>())
  const markerRefs = useRef(new Map<string, HTMLElement>())
  const { widthM, heightM } = workspace.plan
  const movers = workspace.elements.filter(e => Object.hasOwn(result.tracks, e.id))

  useEffect(() => {
    const engine = new Warehouse3D(hostRef.current!)
    engineRef.current = engine
    return () => { engine.dispose(); engineRef.current = null }
  }, [])

  useEffect(() => {
    const e = engineRef.current!
    e.setLayout({ widthM, heightM }, workspace.elements, result.tracks, result.dt)
    e.setTracks(result.tracks, result.routes)
  }, [widthM, heightM, workspace.elements, result])

  useEffect(() => { engineRef.current!.setTheme(theme) }, [theme])
  useEffect(() => { engineRef.current!.setTime(time) }, [time])
  useEffect(() => { engineRef.current!.setRoute(routeId) }, [routeId])
  useEffect(() => {
    engineRef.current!.setMarkers(markers.map(ev => {
      const p = ev.posM ?? { x: ev.pos.x * widthM, y: ev.pos.y * heightM }
      return { id: ev.id, x: p.x, y: p.y, severe: ev.type !== 'near', active: ev.id === activeId }
    }))
  }, [markers, activeId, widthM, heightM])

  // 매 프레임 그린 직후 HTML 이름표 · 마커를 3D 위치에 맞춘다
  useEffect(() => {
    const e = engineRef.current!
    const place = (node: HTMLElement | undefined, p: ReturnType<Project>) => {
      if (!node) return
      node.style.transform = `translate(${p.left}px, ${p.top}px)`
      node.style.visibility = p.visible ? 'visible' : 'hidden'
    }
    e.onRender = project => {
      for (const [id, node] of labelRefs.current) {
        const a = e.moverAnchor(id)
        if (a) place(node, project(a.x, a.y, a.h))
      }
      for (const ev of markers) {
        const p = ev.posM ?? { x: ev.pos.x * widthM, y: ev.pos.y * heightM }
        place(markerRefs.current.get(ev.id), project(p.x, p.y, 0))
      }
    }
    return () => { e.onRender = null }
  }, [markers, widthM, heightM])

  useImperativeHandle(ref, () => ({
    focus: (x, y) => engineRef.current?.focus(x, y),
    zoom: f => engineRef.current?.zoom(f),
    rotate: () => engineRef.current?.rotate(90),
    reset: () => engineRef.current?.resetView(),
  }), [])

  return (
    <div className="live3d">
      <div ref={hostRef} className="live3d__canvas" aria-label="작업장 3D 재생" role="img" />
      <div className="live3d__overlay">
        {movers.map(el => (
          <span key={el.id} className={'live3d__name' + (el.id === routeId ? ' is-active' : '')}
            ref={node => { if (node) labelRefs.current.set(el.id, node); else labelRefs.current.delete(el.id) }}>
            {el.label}
          </span>
        ))}
        {markers.map(ev => (
          <div key={ev.id} className="live3d__anchor"
            ref={node => { if (node) markerRefs.current.set(ev.id, node); else markerRefs.current.delete(ev.id) }}>
            <RiskMarker id={ev.id} active={ev.id === activeId} onClick={() => onMarker(ev)} />
          </div>
        ))}
      </div>
      <p className="live3d__hint">드래그: 회전 · 휠: 확대 · 우클릭 드래그: 이동</p>
    </div>
  )
}
