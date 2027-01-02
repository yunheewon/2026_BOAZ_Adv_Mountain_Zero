import { useState, type ComponentProps } from 'react'
import { Button } from '../src/components/Button'
import { normDeg, speedKmh, type MotionElement } from './motion'
import { PropertiesPopover as Properties } from '../src/pages/layout/PropertiesPopover'
import { CATALOG_BY_TYPE, ROUTE_OPTIONS } from './catalog'

function NumberInput({ label, value, step, commit }: {
  label: string; value: number; step: number; commit: (v: number) => void
}) {
  const [draft, edit] = useState<string | null>(null)
  return <input type="number" className="props__input" aria-label={label} step={step}
    value={draft ?? Number(value.toFixed(4))}
    onChange={e => edit(e.target.value)}
    onBlur={() => {
      if (draft && Number.isFinite(Number(draft))) commit(Number(draft))
      edit(null)
    }}
    onKeyDown={e => {
      if (e.key === 'Enter') e.currentTarget.blur()
      if (e.key === 'Escape') edit(null)
    }} />
}

type Props = ComponentProps<typeof Properties>

export function PropertiesPopover(props: Props) {
  const { el } = props
  if (el.type === 'worker' || el.type === 'forklift') return <MotionProperties key={el.id} {...props} />
  if (!CATALOG_BY_TYPE[el.type].vehicle) return <Properties {...props} />
  return <Properties {...props} el={{ ...el, route: ROUTE_OPTIONS[0], maxSpeedKmh: speedKmh(el) }} />
}

function MotionProperties({ el, side, onChange, onDelete, onClose, onDrawPath }: Props) {
  const item: MotionElement = el
  const worker = el.type === 'worker'
  const change = (patch: Partial<MotionElement>) => onChange(patch)
  const row = (label: string, unit: string, value: number, step: number, commit: (v: number) => void) =>
    <div className="props__row">
      <label>{label}</label>
      <span className="props__value">
        <NumberInput {...{ label, value, step, commit }} />
        <span className="props__unit">{unit}</span>
      </span>
    </div>
  return (
    <div className={'props props--' + side} role="dialog" aria-label={el.label + ' 속성'}
      onPointerDown={e => e.stopPropagation()} style={{ maxHeight: '95%', overflowY: 'auto' }}>
      <input className="props__title" aria-label="이름" value={el.label}
        onChange={e => change({ label: e.target.value })} />
      {!el.label.includes(CATALOG_BY_TYPE[el.type].label) &&
        <p className="props__kind">{CATALOG_BY_TYPE[el.type].label}</p>}
      <div className="props__rows">
        {row('위치 X', 'm', el.x + el.w / 2, 0.5, v => change({ x: v - el.w / 2 }))}
        {row('위치 Y', 'm', el.y + el.h / 2, 0.5, v => change({ y: v - el.h / 2 }))}
        {row('방향', '°', el.rotation, 15, v => change({ rotation: normDeg(v) }))}
        {worker ? row('신체 지름', 'm', Math.max(el.w, el.h), 0.05,
          v => v > 0 && change({ w: v, h: v })) :
          <div className="props__row">
            <label>길이 × 너비</label>
            <span className="props__value">
              <NumberInput label="길이" value={el.w} step={0.1} commit={v => v > 0 && change({ w: v })} />
              <span className="props__times">×</span>
              <NumberInput label="너비" value={el.h} step={0.1} commit={v => v > 0 && change({ h: v })} />
              <span className="props__unit">m</span>
            </span>
          </div>}
        {row('목표 속도', 'km/h', speedKmh(el), 0.01, v => v > 0 && v <= 25 && change({ maxSpeedKmh: v }))}
        {row('가속도', 'm/s²', item.accelerationMps2 ?? (worker ? 0.65 : 1), 0.05,
          v => v > 0 && change({ accelerationMps2: v }))}
        {row('감속도', 'm/s²', item.decelerationMps2 ?? 1, 0.05,
          v => v > 0 && change({ decelerationMps2: v }))}
        <div className="props__row props__row--path">
          <span className="props__label">이동 경로</span>
          <span className="props__path">
            <span className="props__path-state">{el.path?.length ? `직접 지정 · ${el.path.length}개 지점` : '자동'}</span>
            {onDrawPath && (
              <button type="button" className="props__path-btn" onClick={onDrawPath}>
                {el.path?.length ? '다시 그리기' : '동선 그리기'}
              </button>
            )}
            {!!el.path?.length && (
              <button type="button" className="props__path-btn props__path-btn--clear" onClick={() => onChange({ path: undefined })}>
                지우기
              </button>
            )}
          </span>
        </div>
      </div>
      <div className="props__actions">
        <Button size="sm" className="props__delete" onClick={onDelete}>삭제</Button>
        <Button variant="primary" className="props__done" onClick={onClose}>완료</Button>
      </div>
    </div>
  )
}
