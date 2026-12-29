import { useRef, useState } from 'react'
import { GlobalNav } from '../components/GlobalNav'
import { StageNav } from '../components/StageNav'
import { PageHeader } from '../components/PageHeader'
import { Button } from '../components/Button'
import { canRecognizeAgain, recognizeAgain } from '../api/forksight'
import { useElementSize } from '../hooks/useElementSize'
import { navigate, paths } from '../router'
import { useAppState } from '../state/AppState'
import type { FloorPlan, LayoutElement, Workspace } from '../types'
import './plan.css'

const fmt = (n: number) => n.toFixed(1)

/** 서버가 크기를 어떻게 정했는지에 따른 안내 문구 */
const SCALE_NOTES: Record<string, string> = {
  dimension_text: '도면에 적힌 치수를 읽어 크기를 맞췄습니다. 다르면 가로 길이를 고치고 다시 인식하세요.',
  object_size: '치수를 읽지 못해 선반 크기로 어림했습니다. 실제 가로 길이를 넣고 다시 인식하면 더 정확합니다.',
  assumed_wall: '처음 크기는 어림값입니다. 실제 가로 길이를 넣고 다시 인식하면 더 정확합니다.',
}

/** Figma "03a / 업로드 도면 확인" */
export function PlanCheckPage({ workspace }: { workspace: Workspace }) {
  const { updateWorkspace } = useAppState()
  const [plan, setPlan] = useState<FloorPlan>(workspace.plan)
  const [elements, setElements] = useState<LayoutElement[]>(workspace.elements)
  const [selected, setSelected] = useState<string | null>(null)
  const [recognizing, setRecognizing] = useState(false)
  const [recognizeNote, setRecognizeNote] = useState<string | null>(null)
  const [areaRef, area] = useElementSize<HTMLDivElement>()
  const drag = useRef<{ id: string; x: number; y: number; ox: number; oy: number } | null>(null)

  const aspect = plan.widthM / plan.heightM
  const boxW = Math.max(0, Math.min(area.width, area.height * aspect, 950))
  const boxH = boxW / aspect
  const pxPerM = boxW / plan.widthM

  const setNum = (key: 'widthM' | 'heightM' | 'gridM' | 'rotation', raw: string, min: number, max: number) => {
    const v = Number(raw)
    if (!Number.isFinite(v)) return
    const next = Math.min(max, Math.max(min, v))
    // 인식된 크기는 어림값일 수 있다. 가로·세로를 고치면 인식된 요소도 같은 비율로 늘리거나 줄인다.
    // 숫자를 한 글자씩 치는 동안(예: 40 → "4" → "40")에도 불리므로 여기서는 반올림·최소 크기 보정을 하지 않는다.
    // 그래야 5m 로 줄었다가 40m 로 돌아와도 모양이 그대로다. 반올림은 "배치 시작" 때 한 번만 한다.
    if ((key === 'widthM' || key === 'heightM') && next !== plan[key]) {
      const sx = key === 'widthM' ? next / plan.widthM : 1
      const sy = key === 'heightM' ? next / plan.heightM : 1
      setElements((els) =>
        els.map((el) => {
          const turned = Math.round(el.rotation / 90) % 2 !== 0 // 90°·270° 로 놓인 요소는 너비가 세로 방향이다
          const w = el.w * (turned ? sy : sx)
          const h = el.h * (turned ? sx : sy)
          const cx = (el.x + el.w / 2) * sx
          const cy = (el.y + el.h / 2) * sy
          return { ...el, x: cx - w / 2, y: cy - h / 2, w, h }
        }),
      )
    }
    setPlan((p) => ({ ...p, [key]: next }))
  }

  const start = () => {
    const r2 = (n: number) => Math.round(n * 100) / 100
    const rounded = elements.map((el) => ({ ...el, x: r2(el.x), y: r2(el.y), w: r2(el.w), h: r2(el.h) }))
    updateWorkspace(workspace.id, { plan, elements: rounded, status: 'editing' })
    navigate(paths.layout(workspace.id))
  }

  // 처음 인식은 크기를 어림해서 한다. 실제 가로 길이를 넣고 다시 인식하면 선반·기둥을 더 정확히 찾는다
  const recognize = async () => {
    setRecognizing(true)
    setRecognizeNote(null)
    try {
      const again = await recognizeAgain(plan, plan.widthM)
      setPlan((p) => ({ ...again.plan, gridM: p.gridM, rotation: p.rotation }))
      setElements(again.elements)
      setSelected(null)
      setRecognizeNote(`가로 ${fmt(again.plan.widthM)} m 기준으로 다시 인식했습니다.`)
    } catch (e) {
      setRecognizeNote(e instanceof Error ? e.message : '다시 인식하지 못했습니다.')
    } finally {
      setRecognizing(false)
    }
  }

  const gridStep = plan.gridM * pxPerM

  return (
    <div className="page">
      <GlobalNav />
      <StageNav workspace={workspace} stage="layout" />
      <PageHeader title="도면 확인" subtitle={`${workspace.name}  |  도면의 크기와 방향을 확인하세요.`}>
        <Button variant="primary" className="plan__start" onClick={start}>
          배치 시작
        </Button>
      </PageHeader>

      <div className="plan">
        <section className="plan__props fs-card" aria-labelledby="plan-props-title">
          <h2 id="plan-props-title" className="fs-card__title">
            도면 설정
          </h2>
          <dl className="plan__rows">
            <div className="plan__row">
              <dt>파일</dt>
              <dd className="plan__file" title={plan.fileName}>
                {plan.fileName}
              </dd>
            </div>
            <NumberRow label="가로 길이" unit="m" value={plan.widthM} step={0.5} onChange={(v) => setNum('widthM', v, 5, 500)} />
            <NumberRow label="세로 길이" unit="m" value={plan.heightM} step={0.5} onChange={(v) => setNum('heightM', v, 5, 500)} />
            <NumberRow label="격자 간격" unit="m" value={plan.gridM} step={0.5} onChange={(v) => setNum('gridM', v, 0.5, 10)} />
            <NumberRow label="회전" unit="°" value={plan.rotation} step={90} onChange={(v) => setNum('rotation', v, -360, 360)} />
          </dl>
          {canRecognizeAgain(plan) && (
            <div className="plan__again">
              <Button onClick={recognize} disabled={recognizing}>
                {recognizing ? '인식 중…' : '이 가로 길이로 다시 인식'}
              </Button>
              <p className="plan__hint">
                {recognizeNote ?? SCALE_NOTES[plan.scaleSource ?? ''] ?? SCALE_NOTES.assumed_wall}
              </p>
            </div>
          )}
          <p className="plan__note">실측 길이를 기준으로 도면과 격자를 맞춥니다.</p>
          <p className="plan__hint">미리보기의 구역을 끌어 위치를 고칠 수 있습니다.</p>
        </section>

        <section className="plan__preview fs-card" aria-labelledby="plan-preview-title">
          <h2 id="plan-preview-title" className="plan__preview-title">
            도면 미리보기
          </h2>
          <div className="plan__area" ref={areaRef}>
            <div className="plan__frame" style={{ width: boxW, height: boxH }}>
              <span className="plan__dim plan__dim--w">{fmt(plan.widthM)} m</span>
              <span className="plan__dim plan__dim--h">{fmt(plan.heightM)} m</span>
              <div
                className="plan__geometry"
                style={{
                  transform: `rotate(${plan.rotation}deg)`,
                  backgroundSize: `${gridStep}px ${gridStep}px`,
                }}
                onPointerDown={(e) => e.target === e.currentTarget && setSelected(null)}
              >
                {plan.previewUrl && <img className="plan__image" src={plan.previewUrl} alt="업로드한 도면" />}
                {elements.map((el) => (
                  <div
                    key={el.id}
                    className={`plan__shape plan__shape--${el.type} ${selected === el.id ? 'is-selected' : ''}`}
                    style={{
                      left: el.x * pxPerM,
                      top: el.y * pxPerM,
                      width: el.w * pxPerM,
                      height: el.h * pxPerM,
                      transform: `rotate(${el.rotation}deg)`,
                    }}
                    title={el.label}
                    onPointerDown={(e) => {
                      e.currentTarget.setPointerCapture(e.pointerId)
                      setSelected(el.id)
                      drag.current = { id: el.id, x: e.clientX, y: e.clientY, ox: el.x, oy: el.y }
                    }}
                    onPointerMove={(e) => {
                      const d = drag.current
                      if (!d || d.id !== el.id) return
                      const nx = Math.round((d.ox + (e.clientX - d.x) / pxPerM) * 10) / 10
                      const ny = Math.round((d.oy + (e.clientY - d.y) / pxPerM) * 10) / 10
                      setElements((list) => list.map((it) => (it.id === el.id ? { ...it, x: nx, y: ny } : it)))
                    }}
                    onPointerUp={() => (drag.current = null)}
                  >
                    {selected === el.id && <span className="plan__shape-label">{el.label}</span>}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  )
}

function NumberRow({
  label,
  unit,
  value,
  step,
  onChange,
}: {
  label: string
  unit: string
  value: number
  step: number
  onChange: (raw: string) => void
}) {
  return (
    <div className="plan__row">
      <dt>
        <label htmlFor={`plan-${label}`}>{label}</label>
      </dt>
      <dd>
        <input
          id={`plan-${label}`}
          className="plan__input"
          type="number"
          step={step}
          value={unit === 'm' ? fmt(value) : value}
          onChange={(e) => onChange(e.target.value)}
        />
        <span>{unit}</span>
      </dd>
    </div>
  )
}
