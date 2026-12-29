import { useRef, useState, type ReactNode } from 'react'
import type { ElementType, LayoutElement } from '../../types'
import { CATALOG_BY_TYPE, MOVER_TYPES } from '../../data/catalog'
import { ElementView } from './ElementView'
import { DRAG_MIME } from './Palette'
import { normDeg, resizeElement, round1, type HandleDir } from './geometry'

type Gesture =
  | { kind: 'move'; id: string; px: number; py: number; start: LayoutElement; moved: boolean }
  | { kind: 'resize'; id: string; dir: HandleDir; px: number; py: number; start: LayoutElement; moved: boolean }
  | { kind: 'rotate'; id: string; cx: number; cy: number; start: LayoutElement; moved: boolean }

type Point = { x: number; y: number }

/** 동선 그리기 중일 때 넘긴다 */
export interface PathDrawing {
  id: string
  points: Point[]
  onAdd: (p: Point) => void
  /** 그리기를 마친다. 펜으로 그린 선은 extra 로 함께 넘긴다 */
  onFinish: (extra?: Point[]) => void
}

const snapHalf = (v: number) => Math.round(v * 2) / 2
const round2 = (v: number) => Math.round(v * 100) / 100
/** 펜 선의 점 간격 (m) · 단순화 허용 오차 (m) · 최대 점 수 */
const PEN_STEP = 0.2
const PEN_TOLERANCE = 0.25
const MAX_POINTS = 150

/** Ramer–Douglas–Peucker: 모양을 유지하면서 점 수를 줄인다 */
function simplify(points: Point[], tol: number): Point[] {
  if (points.length < 3) return points
  const [a, b] = [points[0], points[points.length - 1]]
  const len = Math.hypot(b.x - a.x, b.y - a.y)
  let maxD = 0
  let idx = 0
  for (let i = 1; i < points.length - 1; i++) {
    const p = points[i]
    const d = len
      ? Math.abs((b.y - a.y) * p.x - (b.x - a.x) * p.y + b.x * a.y - b.y * a.x) / len
      : Math.hypot(p.x - a.x, p.y - a.y)
    if (d > maxD) [maxD, idx] = [d, i]
  }
  if (maxD <= tol) return [a, b]
  return [...simplify(points.slice(0, idx + 1), tol).slice(0, -1), ...simplify(points.slice(idx), tol)]
}

interface LayoutCanvasProps {
  widthM: number
  heightM: number
  gridM: number
  scale: number
  showGrid: boolean
  elements: LayoutElement[]
  selectedId: string | null
  onSelect: (id: string | null) => void
  /** 제스처 첫 움직임 직전 — 실행 취소 기록용 */
  onBeginChange: () => void
  onChangeElement: (id: string, patch: Partial<LayoutElement>) => void
  onDropNew: (type: ElementType, xM: number, yM: number) => void
  drawing?: PathDrawing | null
  children?: ReactNode
}

export function LayoutCanvas({
  widthM,
  heightM,
  gridM,
  scale,
  showGrid,
  elements,
  selectedId,
  onSelect,
  onBeginChange,
  onChangeElement,
  onDropNew,
  drawing,
  children,
}: LayoutCanvasProps) {
  const stageRef = useRef<HTMLDivElement>(null)
  const gesture = useRef<Gesture | null>(null)
  const [hover, setHover] = useState<Point | null>(null)
  /** 펜으로 그리는 중인 선 (누른 채 끌기) */
  const [stroke, setStroke] = useState<Point[] | null>(null)
  const pressed = useRef<{ start: Point; dragged: boolean } | null>(null)

  const centerOf = (el: LayoutElement) => ({ x: el.x + el.w / 2, y: el.y + el.h / 2 })
  const drawingEl = drawing ? elements.find((e) => e.id === drawing.id) : undefined

  /** 화면 좌표 → 동선 지점 (0.5 m 단위, Shift 는 직전 지점에서 수평·수직) */
  const toPoint = (e: React.PointerEvent): Point => {
    const rect = stageRef.current!.getBoundingClientRect()
    let x = Math.min(widthM, Math.max(0, snapHalf((e.clientX - rect.left) / scale)))
    let y = Math.min(heightM, Math.max(0, snapHalf((e.clientY - rect.top) / scale)))
    const prev = drawing?.points.at(-1) ?? (drawingEl && centerOf(drawingEl))
    if (e.shiftKey && prev) {
      if (Math.abs(x - prev.x) > Math.abs(y - prev.y)) y = prev.y
      else x = prev.x
    }
    return { x, y }
  }

  /** 펜 입력용 원래 좌표 (격자에 맞추지 않음) */
  const rawPoint = (e: React.PointerEvent): Point => {
    const rect = stageRef.current!.getBoundingClientRect()
    return {
      x: Math.min(widthM, Math.max(0, round2((e.clientX - rect.left) / scale))),
      y: Math.min(heightM, Math.max(0, round2((e.clientY - rect.top) / scale))),
    }
  }

  const endStroke = (e: React.PointerEvent) => {
    const press = pressed.current
    pressed.current = null
    if (!drawing || !press) return
    const line = stroke
    setStroke(null)
    if (press.dragged && line && line.length > 1) {
      // 펜 선: 단순화한 뒤 바로 마친다
      const from = drawing.points.at(-1) ?? (drawingEl ? centerOf(drawingEl) : line[0])
      let tol = PEN_TOLERANCE
      let pts = simplify([from, ...line], tol)
      while (pts.length > MAX_POINTS) pts = simplify([from, ...line], (tol *= 1.5))
      drawing.onFinish(pts.slice(1))
      return
    }
    // 짧은 클릭: 지점 하나 추가, 같은 지점을 다시 누르면 (더블클릭) 마친다
    const p = toPoint(e)
    const last = drawing.points.at(-1)
    if (last && Math.hypot(last.x - p.x, last.y - p.y) < 0.3) drawing.onFinish()
    else drawing.onAdd(p)
  }

  const begin = (e: React.PointerEvent, g: Gesture) => {
    e.stopPropagation()
    e.preventDefault()
    stageRef.current?.setPointerCapture(e.pointerId)
    gesture.current = g
    onSelect(g.id)
  }

  const onMove = (e: React.PointerEvent) => {
    const g = gesture.current
    if (!g) return
    if (!g.moved) {
      onBeginChange()
      g.moved = true
    }
    if (g.kind === 'move') {
      const nx = round1(g.start.x + (e.clientX - g.px) / scale)
      const ny = round1(g.start.y + (e.clientY - g.py) / scale)
      onChangeElement(g.id, { x: nx, y: ny })
    } else if (g.kind === 'resize') {
      onChangeElement(g.id, resizeElement(g.start, g.dir, (e.clientX - g.px) / scale, (e.clientY - g.py) / scale))
    } else {
      const deg = (Math.atan2(e.clientY - g.cy, e.clientX - g.cx) * 180) / Math.PI + 90
      const snapped = e.altKey ? deg : Math.round(deg / 15) * 15
      onChangeElement(g.id, { rotation: normDeg(snapped) })
    }
  }

  const end = () => {
    gesture.current = null
  }

  // 바닥 표시(통로)가 아래, 이동 주체가 위
  const ordered = [...elements].sort((a, b) => CATALOG_BY_TYPE[a.type].layer - CATALOG_BY_TYPE[b.type].layer)

  return (
    <div
      ref={stageRef}
      className={`lcanvas ${showGrid ? 'has-grid' : ''} ${drawing ? 'is-drawing' : ''}`}
      style={{
        width: widthM * scale,
        height: heightM * scale,
        backgroundSize: `${gridM * scale}px ${gridM * scale}px`,
      }}
      onPointerDownCapture={(e) => {
        if (!drawing || e.button !== 0) return
        e.stopPropagation()
        e.preventDefault()
        stageRef.current?.setPointerCapture(e.pointerId)
        const p = rawPoint(e)
        pressed.current = { start: p, dragged: false }
      }}
      onPointerDown={(e) => {
        if (e.target === e.currentTarget) onSelect(null)
      }}
      onPointerMove={(e) => {
        if (!drawing) return onMove(e)
        const press = pressed.current
        if (!press) return setHover(toPoint(e))
        const p = rawPoint(e)
        if (!press.dragged && Math.hypot(p.x - press.start.x, p.y - press.start.y) * scale < 6) return
        press.dragged = true
        setHover(null)
        setStroke((s) => {
          const last = s?.at(-1)
          if (!s || !last) return [press.start, p]
          return Math.hypot(p.x - last.x, p.y - last.y) >= PEN_STEP ? [...s, p] : s
        })
      }}
      onPointerLeave={() => setHover(null)}
      onPointerUp={(e) => {
        if (drawing) endStroke(e)
        else end()
      }}
      onPointerCancel={() => {
        pressed.current = null
        setStroke(null)
        end()
      }}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes(DRAG_MIME)) {
          e.preventDefault()
          e.dataTransfer.dropEffect = 'copy'
        }
      }}
      onDrop={(e) => {
        const type = e.dataTransfer.getData(DRAG_MIME) as ElementType
        if (!type) return
        e.preventDefault()
        const rect = e.currentTarget.getBoundingClientRect()
        onDropNew(type, (e.clientX - rect.left) / scale, (e.clientY - rect.top) / scale)
      }}
    >
      {ordered.map((el) => (
        <ElementView
          key={el.id}
          el={el}
          scale={scale}
          selected={el.id === selectedId}
          onBodyDown={(e, target) =>
            begin(e, { kind: 'move', id: target.id, px: e.clientX, py: e.clientY, start: target, moved: false })
          }
          onHandleDown={(e, target, dir) =>
            begin(e, { kind: 'resize', id: target.id, dir, px: e.clientX, py: e.clientY, start: target, moved: false })
          }
          onRotateDown={(e, target) => {
            const rect = stageRef.current!.getBoundingClientRect()
            begin(e, {
              kind: 'rotate',
              id: target.id,
              cx: rect.left + (target.x + target.w / 2) * scale,
              cy: rect.top + (target.y + target.h / 2) * scale,
              start: target,
              moved: false,
            })
          }}
        />
      ))}
      <svg className="lpaths" viewBox={`0 0 ${widthM} ${heightM}`} aria-hidden>
        {elements
          .filter((el) => MOVER_TYPES.has(el.type) && (drawing?.id === el.id || el.path?.length))
          .map((el) => {
            const isDrawing = drawing?.id === el.id
            const drawn = isDrawing ? [...drawing.points, ...(stroke ?? [])] : el.path
            const pts = [centerOf(el), ...(drawn ?? [])]
            const on = isDrawing || el.id === selectedId
            const end = pts.at(-1)!
            const w = 1 / scale
            return (
              <g key={el.id} className={on ? 'is-on' : ''}>
                <polyline
                  className="lpaths__line"
                  points={pts.map((p) => `${p.x},${p.y}`).join(' ')}
                  strokeWidth={(on ? 2.5 : 1.8) * w}
                />
                {pts.length <= 12 && pts.slice(1, -1).map((p, i) => (
                  <circle key={i} className="lpaths__dot" cx={p.x} cy={p.y} r={3.5 * w} strokeWidth={1.6 * w} />
                ))}
                {pts.length > 1 && <circle className="lpaths__end" cx={end.x} cy={end.y} r={5 * w} />}
                {isDrawing && hover && (
                  <line
                    className="lpaths__preview"
                    x1={end.x}
                    y1={end.y}
                    x2={hover.x}
                    y2={hover.y}
                    strokeWidth={2 * w}
                    strokeDasharray={`${4 * w} ${4 * w}`}
                  />
                )}
              </g>
            )
          })}
      </svg>
      {children}
    </div>
  )
}
