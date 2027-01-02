import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { GlobalNav } from '../../components/GlobalNav'
import { StageNav } from '../../components/StageNav'
import { Button } from '../../components/Button'
import { Menu } from '../../components/Menu'
import { Caret } from '../../components/Caret'
import { useElementSize } from '../../hooks/useElementSize'
import { runBaselineSimulation, uploadFloorPlan } from '../../api/forksight'
import { CATALOG_BY_TYPE } from '../../data/catalog'
import { navigate, paths } from '../../router'
import { useAppState } from '../../state/AppState'
import type { ElementType, FloorPlan, LayoutElement, Workspace } from '../../types'
import { Palette } from './Palette'
import { LayoutCanvas } from './LayoutCanvas'
import { PropertiesPopover } from './PropertiesPopover'
import { SimSettingsDialog } from './SimSettingsDialog'
import { createElement, normDeg, round1 } from './geometry'
import './layout.css'

/** 확대 비율 (%) — 100% 는 작업장 전체가 화면에 맞는 크기 */
const ZOOMS = [50, 75, 100, 150, 200, 300, 400, 600, 800, 1200, 1600, 2400]
const MIN_ZOOM = 50
/** 최대 확대: 1 m 가 이 픽셀이 될 때까지 (최소 400%) */
const MAX_PX_PER_M = 60
const clampNum = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
const HISTORY_LIMIT = 100

/** Figma "03 / 배치 · 빈 작업장" · "04 / 배치 · 편집 중" · "04b / 컴팩트 좌측 요소 목록" */
export function LayoutPage({ workspace }: { workspace: Workspace }) {
  const { updateWorkspace } = useAppState()
  const [elements, setElements] = useState<LayoutElement[]>(workspace.elements)
  const [history, setHistory] = useState<LayoutElement[][]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [zoom, setZoom] = useState(100)
  const [showGrid, setShowGrid] = useState(true)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [running, setRunning] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)
  /** 동선을 그리는 중인 이동 주체와 지금까지 찍은 지점 */
  const [drawing, setDrawing] = useState<{ id: string; points: { x: number; y: number }[] } | null>(null)
  const [viewRef, view] = useElementSize<HTMLDivElement>()
  const fileRef = useRef<HTMLInputElement>(null)

  const { widthM, heightM, gridM } = workspace.plan
  const fit = Math.max(1, Math.min((view.width - 2) / widthM, (view.height - 2) / heightM))
  const maxZoom = Math.max(400, Math.ceil((MAX_PX_PER_M / fit) * 100))
  const zoomNow = Math.min(zoom, maxZoom)
  const scale = (fit * zoomNow) / 100

  // 확대·축소할 때 기준점(마우스 위치)이 화면에서 움직이지 않도록 스크롤을 맞춘다
  const anchor = useRef<{ mx: number; my: number; cx: number; cy: number } | null>(null)
  const scaleRef = useRef(scale)
  const maxZoomRef = useRef(maxZoom)
  useLayoutEffect(() => {
    scaleRef.current = scale
    maxZoomRef.current = maxZoom
  }, [scale, maxZoom])

  const zoomAt = useCallback(
    (next: (z: number) => number, cx?: number, cy?: number) => {
      const node = viewRef.current
      const canvas = node?.querySelector<HTMLElement>('.lcanvas')
      if (node && canvas) {
        const box = node.getBoundingClientRect()
        const x = cx ?? box.left + box.width / 2
        const y = cy ?? box.top + box.height / 2
        const r = canvas.getBoundingClientRect()
        anchor.current = { mx: (x - r.left) / scaleRef.current, my: (y - r.top) / scaleRef.current, cx: x, cy: y }
      }
      setZoom((z) => clampNum(Math.round(next(Math.min(z, maxZoomRef.current))), MIN_ZOOM, maxZoomRef.current))
    },
    [viewRef],
  )

  useLayoutEffect(() => {
    const a = anchor.current
    const node = viewRef.current
    const canvas = node?.querySelector<HTMLElement>('.lcanvas')
    if (!a || !node || !canvas) return
    anchor.current = null
    const r = canvas.getBoundingClientRect()
    node.scrollLeft += r.left + a.mx * scale - a.cx
    node.scrollTop += r.top + a.my * scale - a.cy
  }, [scale, viewRef])

  // Ctrl(⌘)+휠 · 트랙패드 핀치: 마우스 위치 기준 확대. 그냥 휠은 스크롤
  useEffect(() => {
    const node = viewRef.current
    if (!node) return
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return
      e.preventDefault()
      const k = Math.abs(e.deltaY) < 40 ? 0.01 : 0.002
      zoomAt((z) => z * Math.exp(-e.deltaY * k), e.clientX, e.clientY)
    }
    node.addEventListener('wheel', onWheel, { passive: false })
    return () => node.removeEventListener('wheel', onWheel)
  }, [viewRef, zoomAt])

  // Space+드래그 · 휠 버튼 드래그: 화면 이동
  const [spaceDown, setSpaceDown] = useState(false)
  const pan = useRef<{ x: number; y: number; left: number; top: number } | null>(null)
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.code !== 'Space' || (e.target as HTMLElement).closest('input, select, textarea, button')) return
      e.preventDefault()
      setSpaceDown(true)
    }
    const up = (e: KeyboardEvent) => {
      if (e.code === 'Space') setSpaceDown(false)
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
    }
  }, [])

  // 배치가 바뀌면 작업장에 저장 (TODO(API): 로그인 상태면 PUT /api/v1/workspaces/:id 로 동기화)
  const elementsRef = useRef(elements)
  useLayoutEffect(() => {
    elementsRef.current = elements
  }, [elements])
  useEffect(() => {
    if (elements === workspace.elements) return
    const t = setTimeout(() => updateWorkspace(workspace.id, { elements, status: workspace.result ? 'done' : 'editing' }), 250)
    return () => clearTimeout(t)
  }, [elements, workspace.elements, workspace.id, workspace.result, updateWorkspace])

  const remember = useCallback(() => {
    setHistory((h) => [...h.slice(-HISTORY_LIMIT + 1), elementsRef.current])
  }, [])

  const commit = useCallback(
    (next: (list: LayoutElement[]) => LayoutElement[]) => {
      remember()
      setElements(next)
    },
    [remember],
  )

  const patchElement = useCallback((id: string, patch: Partial<LayoutElement>) => {
    setElements((list) => list.map((e) => (e.id === id ? { ...e, ...patch } : e)))
  }, [])

  // 작업장 크기를 바꾸기 직전의 배치 → 그때의 작업장 크기 (실행 취소 때 함께 되돌린다)
  const planBefore = useRef(new WeakMap<LayoutElement[], FloorPlan>())
  const undo = useCallback(() => {
    const last = history.at(-1)
    if (!last) return
    setElements(last)
    setHistory((h) => h.slice(0, -1))
    const plan = planBefore.current.get(last)
    if (plan) updateWorkspace(workspace.id, { plan, elements: last })
  }, [history, updateWorkspace, workspace.id])

  const deleteSelected = useCallback(() => {
    if (!selectedId) return
    commit((list) => list.filter((e) => e.id !== selectedId))
    setSelectedId(null)
  }, [commit, selectedId])

  const addElement = (type: ElementType, xM?: number, yM?: number) => {
    const item = CATALOG_BY_TYPE[type]
    const x = xM !== undefined ? xM - item.w / 2 : widthM / 2 - item.w / 2 + (elements.length % 5) * 1.5
    const y = yM !== undefined ? yM - item.h / 2 : heightM / 2 - item.h / 2 + (elements.length % 5) * 1.5
    const el = createElement(type, x, y, elements)
    commit((list) => [...list, el])
    setSelectedId(el.id)
  }

  const finishDrawing = useCallback((extra?: { x: number; y: number }[]) => {
    setDrawing((d) => {
      const points = d ? [...d.points, ...(extra ?? [])] : []
      if (d && points.length) {
        commit((list) => list.map((x) => (x.id === d.id ? { ...x, path: points } : x)))
      }
      return null
    })
  }, [commit])

  // 단축키: R 회전 · Delete 삭제 · Ctrl+Z 실행 취소 · 방향키 이동 · Esc 선택 해제
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (settingsOpen || t.closest('input, select, textarea')) return
      // 동선 그리기: Enter 완료 · Backspace 마지막 지점 지우기 · Esc 취소
      if (drawing) {
        if (e.key === 'Enter') finishDrawing()
        else if (e.key === 'Escape') setDrawing(null)
        else if (e.key === 'Backspace' || e.key === 'Delete') setDrawing({ ...drawing, points: drawing.points.slice(0, -1) })
        else return
        e.preventDefault()
        return
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        undo()
        return
      }
      if (!selectedId) return
      const sel = elementsRef.current.find((x) => x.id === selectedId)
      if (!sel) return
      if (e.key === 'r' || e.key === 'R') {
        commit((list) => list.map((x) => (x.id === selectedId ? { ...x, rotation: normDeg(x.rotation + (e.shiftKey ? -90 : 90)) } : x)))
      } else if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault()
        deleteSelected()
      } else if (e.key === 'Escape') {
        setSelectedId(null)
      } else if (e.key.startsWith('Arrow')) {
        e.preventDefault()
        const step = e.shiftKey ? 1 : 0.1
        const dx = e.key === 'ArrowLeft' ? -step : e.key === 'ArrowRight' ? step : 0
        const dy = e.key === 'ArrowUp' ? -step : e.key === 'ArrowDown' ? step : 0
        commit((list) => list.map((x) => (x.id === selectedId ? { ...x, x: round1(x.x + dx), y: round1(x.y + dy) } : x)))
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [commit, deleteSelected, drawing, finishDrawing, selectedId, settingsOpen, undo])

  const run = async (durationMin: number) => {
    setRunning(true)
    setRunError(null)
    try {
      const result = await runBaselineSimulation(workspace.id, elements, durationMin)
      updateWorkspace(workspace.id, { elements, result, status: 'done' })
      navigate(paths.simulation(workspace.id))
    } catch (e) {
      setRunError(e instanceof Error ? e.message : '시뮬레이션을 실행하지 못했습니다.')
      setRunning(false)
    }
  }

  const reloadPlan = async (file: File | undefined) => {
    if (!file) return
    const { plan, elements: recognized } = await uploadFloorPlan(file)
    updateWorkspace(workspace.id, { plan, elements: recognized, status: 'ready' })
    navigate(paths.plan(workspace.id))
  }

  // 작업장 크기를 바꾸면 배치도 전체(요소 위치·크기, 동선)를 같은 비율로 늘리거나 줄인다
  const updatePlanSize = (key: 'widthM' | 'heightM', value: number) => {
    if (!Number.isFinite(value)) return
    const next = Math.min(500, Math.max(1, Math.round(value * 10) / 10))
    const prev = workspace.plan[key]
    if (next === prev) return
    const sx = key === 'widthM' ? next / prev : 1
    const sy = key === 'heightM' ? next / prev : 1
    const r2 = (v: number) => Math.round(v * 100) / 100
    const scaled = elements.map((el) => {
      // 90°·270° 로 놓인 요소는 너비가 세로 방향이다
      const turned = Math.round(el.rotation / 90) % 2 !== 0
      const w = Math.max(0.3, r2(el.w * (turned ? sy : sx)))
      const h = Math.max(0.3, r2(el.h * (turned ? sx : sy)))
      const cx = (el.x + el.w / 2) * sx
      const cy = (el.y + el.h / 2) * sy
      return {
        ...el,
        x: r2(cx - w / 2),
        y: r2(cy - h / 2),
        w,
        h,
        ...(el.path ? { path: el.path.map((p) => ({ x: r2(p.x * sx), y: r2(p.y * sy) })) } : {}),
      }
    })
    planBefore.current.set(elementsRef.current, workspace.plan)
    commit(() => scaled)
    updateWorkspace(workspace.id, { plan: { ...workspace.plan, [key]: next }, elements: scaled })
  }

  const selected = elements.find((e) => e.id === selectedId) ?? null
  const empty = elements.length === 0

  return (
    <div className="lpage">
      <GlobalNav />
      {/* 다른 단계 화면과 같은 위치에 두어 화면 전환 시 메뉴가 움직이지 않게 함 */}
      <StageNav workspace={{ ...workspace, elements }} stage="layout" />
      <div className="lpage__body">
        <Palette onAdd={(t) => addElement(t)} />
        <div className="lpage__main">
          <div className="lpage__work">
            <div className="ltoolbar">
              <Button className="ltoolbar__load" onClick={() => fileRef.current?.click()}>
                도면 불러오기
              </Button>
              <input
                ref={fileRef}
                type="file"
                accept="image/*,.pdf,.dxf,.dwg"
                className="visually-hidden"
                onChange={(e) => reloadPlan(e.target.files?.[0])}
              />
              <Button className="ltoolbar__undo" onClick={undo} disabled={!history.length} title="Ctrl+Z">
                실행 취소
              </Button>
              <button className="ltoolbar__grid" role="switch" aria-checked={showGrid} onClick={() => setShowGrid((g) => !g)}>
                격자 표시
                <span className="ltoolbar__switch" aria-hidden />
              </button>
              <Menu
                className="ltoolbar__zoom-wrap"
                align="right"
                value={String(zoomNow)}
                items={ZOOMS.filter((z) => z <= maxZoom).map((z) => ({ value: String(z), label: z === 100 ? '100% · 화면 맞춤' : `${z}%` }))}
                onSelect={(v) => zoomAt(() => Number(v))}
                trigger={({ toggle }) => (
                  <Button className="ltoolbar__zoom" onClick={toggle} aria-label="확대 비율" title="Ctrl(⌘)+휠로 확대·축소 · Space+드래그로 이동">
                    {zoomNow}%
                    <Caret size={12} />
                  </Button>
                )}
              />
              <Button variant="primary" className="ltoolbar__run" onClick={() => setSettingsOpen(true)}>
                시뮬레이션 실행
              </Button>
            </div>
            <div className="lpage__dims" aria-label="작업장 크기">
              <span className="lpage__dims-label">작업장 크기</span>
              <PlanSizeInput key={`width-${widthM}`} label="작업장 너비" value={widthM} onCommit={(value) => updatePlanSize('widthM', value)} />
              <span className="lpage__dims-unit">m</span>
              <span className="lpage__dims-times" aria-hidden>×</span>
              <PlanSizeInput key={`height-${heightM}`} label="작업장 길이" value={heightM} onCommit={(value) => updatePlanSize('heightM', value)} />
              <span className="lpage__dims-unit">m</span>
            </div>
            <div className="lpage__viewport-wrap">
            <div
              className={`lpage__viewport ${spaceDown ? 'is-pan-ready' : ''}`}
              ref={viewRef}
              onPointerDownCapture={(e) => {
                if (!(spaceDown || e.button === 1)) return
                e.preventDefault()
                e.stopPropagation()
                e.currentTarget.setPointerCapture(e.pointerId)
                pan.current = { x: e.clientX, y: e.clientY, left: e.currentTarget.scrollLeft, top: e.currentTarget.scrollTop }
              }}
              onPointerMove={(e) => {
                const p = pan.current
                if (!p) return
                e.currentTarget.scrollLeft = p.left - (e.clientX - p.x)
                e.currentTarget.scrollTop = p.top - (e.clientY - p.y)
              }}
              onPointerUp={() => {
                pan.current = null
              }}
            >
              {view.width > 0 && (
                <LayoutCanvas
                  widthM={widthM}
                  heightM={heightM}
                  gridM={gridM}
                  scale={scale}
                  showGrid={showGrid}
                  elements={elements}
                  selectedId={selectedId}
                  onSelect={setSelectedId}
                  onBeginChange={remember}
                  onChangeElement={patchElement}
                  onDropNew={(type, x, y) => addElement(type, x, y)}
                  drawing={
                    drawing && {
                      ...drawing,
                      onAdd: (p) => setDrawing((d) => d && { ...d, points: [...d.points, p] }),
                      onFinish: finishDrawing,
                    }
                  }
                >
                  {empty && (
                    <div className="lcanvas__empty">
                      <p className="lcanvas__empty-title">좌측 요소를 선택한 뒤 작업장에 배치하세요</p>
                      <p className="lcanvas__empty-sub">또는 도면을 불러와 배치를 시작할 수 있습니다.</p>
                    </div>
                  )}
                </LayoutCanvas>
              )}
            </div>
              {drawing && (
                <div className="ldraw" role="status">
                  <b>{elements.find((e) => e.id === drawing.id)?.label} 동선</b>
                  <span>누른 채 끌어서 그리기 · 클릭으로 지점 추가 · Enter 완료 · Esc 취소</span>
                  <div className="ldraw__actions">
                    <Button size="sm" onClick={() => setDrawing(null)}>
                      취소
                    </Button>
                    <Button size="sm" variant="primary" onClick={() => finishDrawing()} disabled={!drawing.points.length}>
                      완료
                    </Button>
                  </div>
                </div>
              )}
              {selected && !drawing && (
                <PropertiesPopover
                  key={selected.id}
                  el={selected}
                  side={(selected.x + selected.w / 2) / widthM > 0.55 ? 'left' : 'right'}
                  onChange={(patch) => commit((list) => list.map((e) => (e.id === selected.id ? { ...e, ...patch } : e)))}
                  onDelete={deleteSelected}
                  onClose={() => setSelectedId(null)}
                  onDrawPath={() => setDrawing({ id: selected.id, points: [] })}
                />
              )}
            </div>
          </div>
        </div>
      </div>
      {settingsOpen && (
        <SimSettingsDialog
          running={running}
          error={runError}
          onCancel={() => setSettingsOpen(false)}
          onRun={run}
        />
      )}
    </div>
  )
}

function PlanSizeInput({ label, value, onCommit }: { label: string; value: number; onCommit: (value: number) => void }) {
  const [draft, setDraft] = useState(value.toFixed(1))
  const cancelled = useRef(false)

  const commit = () => {
    if (cancelled.current) {
      cancelled.current = false
      return
    }
    const next = Number(draft)
    if (Number.isFinite(next)) onCommit(next)
    else setDraft(value.toFixed(1))
  }

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') event.currentTarget.blur()
    if (event.key === 'Escape') {
      cancelled.current = true
      setDraft(value.toFixed(1))
      event.currentTarget.blur()
    }
  }

  return (
    <input
      className="lpage__dims-input"
      type="number"
      min="1"
      max="500"
      step="0.1"
      value={draft}
      aria-label={label}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={commit}
      onKeyDown={handleKeyDown}
    />
  )
}
