import { useLayoutEffect, useRef, useState } from 'react'
import type { LayoutElement } from '../../types'
import { ElementView } from '../layout/ElementView'
import '../layout/layout.css'

export interface RiskSpot {
  key: string
  label: string
  count: number
  x: number
  y: number
}

const noop = () => {}

/** 결과 분석 — 배치도(실제 배치 요소) 위에 위험 지점을 건수만큼 큰 원으로 표시하는 읽기 전용 지도 */
export function RiskMap({
  elements,
  widthM,
  heightM,
  spots,
  selected,
  onSelect,
}: {
  elements: LayoutElement[]
  widthM: number
  heightM: number
  spots: RiskSpot[]
  selected: string | null
  onSelect: (key: string) => void
}) {
  const boxRef = useRef<HTMLDivElement>(null)
  const [scale, setScale] = useState(0)

  useLayoutEffect(() => {
    const box = boxRef.current
    if (!box) return
    const fit = () => {
      const pad = 24
      setScale(Math.max(1, Math.min((box.clientWidth - pad * 2) / widthM, (box.clientHeight - pad * 2) / heightM)))
    }
    fit()
    const ro = new ResizeObserver(fit)
    ro.observe(box)
    return () => ro.disconnect()
  }, [widthM, heightM])

  const maxCount = Math.max(1, ...spots.map((s) => s.count))

  return (
    <div className="rmap" ref={boxRef}>
      {scale > 0 && (
        <div className="rmap__canvas" style={{ width: widthM * scale, height: heightM * scale }}>
          <div className="rmap__layout" aria-hidden>
            {elements.map((el) => (
              <ElementView key={el.id} el={el} scale={scale} selected={false} onBodyDown={noop} onHandleDown={noop} onRotateDown={noop} />
            ))}
          </div>
          {spots.map((s) => {
            const size = 22 + (s.count / maxCount) * 20
            const on = s.key === selected
            return (
              <button
                key={s.key}
                className={`rmap__spot ${on ? 'is-on' : ''}`}
                style={{ left: s.x * scale, top: s.y * scale, width: size, height: size }}
                onClick={() => onSelect(s.key)}
                aria-label={`${s.label} ${s.count}건`}
                aria-pressed={on}
                title={`${s.label} · ${s.count}건`}
              >
                {s.count}
                {on && <span className="rmap__label">{s.label}</span>}
              </button>
            )
          })}
        </div>
      )}
      <div className="rmap__legend" aria-hidden>
        <span>
          <i style={{ width: 10, height: 10 }} />
          적음
        </span>
        <span>
          <i style={{ width: 16, height: 16 }} />
          많음
        </span>
      </div>
    </div>
  )
}
