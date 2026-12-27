import { useState } from 'react'
import { GlobalNav } from '../src/components/GlobalNav'
import { StageNav } from '../src/components/StageNav'
import { PageHeader } from '../src/components/PageHeader'
import { SceneAnchor } from '../src/components/SceneViewport'
import { MapViewport } from './MapViewport'
import { RiskMarker } from '../src/components/RiskMarker'
import type { LiveResult } from './api'
import { LiveMap } from './LiveMap'
import { fmtClock } from '../src/hooks/usePlayback'
import { navigate, paths } from '../src/router'
import type { RiskType, Workspace } from '../src/types'
import '../src/pages/analysis/analysis.css'

/** Figma "07c / 결과 분석 · 기준안" */
export function LiveResults({ workspace, result }: { workspace: Workspace; result: LiveResult }) {
  const [focus, setFocus] = useState<string | null>(null)
  const minutes = Math.round(result.durationSec / 60)
  const types: RiskType[] = ['near', 'contact']
  const labels = { near: '근접', contact: '점유 겹침', collision: '' }
  const replay = () => navigate(paths.simulation(workspace.id) + (focus ? '?event=' + encodeURIComponent(focus) : ''))
  const maxType = Math.max(1, ...types.map((t) => result.riskByType[t]))
  const maxBin = Math.max(1, ...result.timeBins)
  const binSec = result.durationSec / result.timeBins.length

  return (
    <div className="page">
      <GlobalNav />
      <StageNav workspace={workspace} stage="results" />
      <PageHeader
        title="결과 분석"
        subtitle={`${workspace.name}  |  기준안 · ${minutes}분` + ' · 임시 기준 ' + result.nearM + ' m 미만 · 실제 사고 판정 아님'}
      >
        <button className="an__link-btn" onClick={replay}>
          기준안 재생
        </button>
      </PageHeader>

      <div className="an live-results">
        <section className="an__map fs-card">
          <h2 className="an__title">위험 발생 위치{(focus ? ' · 마커를 누르면 전체 구역이 보입니다' : ' · 구역별 건수')}</h2>
          <MapViewport className="an__scene"
            imageWidth={workspace.plan.widthM} imageHeight={workspace.plan.heightM} alt="기준안 위험 발생 위치">
            <LiveMap workspace={workspace} result={result} />
            {!focus && result.areas.map(area => (
              <SceneAnchor key={area.eventId} x={area.x} y={area.y}>
                <button className="an__cluster" title={area.label + ' · ' + area.count + '건'}
                  onClick={() => setFocus(area.eventId)}>{area.count}</button>
              </SceneAnchor>
            ))}
            {result.events.filter(ev => ev.id === focus).map((ev) => (
              <SceneAnchor key={ev.id} x={ev.pos.x} y={ev.pos.y}>
                <RiskMarker
                  id={ev.id}
                  size="sm"
                  active={focus === ev.id}
                  onClick={() => setFocus((f) => (f === ev.id ? null : ev.id))}
                />
              </SceneAnchor>
            ))}
          </MapViewport>
          {focus && (
            <p className="an__focus">
              {(() => {
                const ev = result.events.find((e) => e.id === focus)!
                return `${ev.id} · ${fmtClock(ev.timeSec)} · ${labels[ev.type]} · ${ev.location}`
              })()}
              <button onClick={replay}>시뮬레이션에서 보기 ›</button>
            </p>
          )}
        </section>

        <section className="an__summary fs-card">
          <h2 className="an__title">실행 요약</h2>
          <dl className="an__rows">
            <div>
              <dt>위험 이벤트</dt>
              <dd>{result.metrics.riskEvents}건</dd>
            </div>
            <div>
              <dt>완료 구간 평균 이동 시간</dt>
              <dd>{!result.metrics.throughput ? '–' : result.metrics.avgTaskSec + '초'}</dd>
            </div>
            <div>
              <dt>이동 완료</dt>
              <dd>
                {result.metrics.throughput}건 / {minutes}분
              </dd>
            </div>
          </dl>
        </section>

        <section className="an__hotspots fs-card">
          <h2 className="an__title">위험 집중 구역</h2>
          <ul>
            {!result.hotspots.length && <li>기록된 근접 이벤트가 없습니다.</li>}
            {result.hotspots.map((h) => (
              <li key={h.label}>
                <button
                  className={h.eventId && focus === h.eventId ? 'is-active' : ''}
                  onClick={() => h.eventId && setFocus((f) => (f === h.eventId ? null : h.eventId!))}
                  disabled={!h.eventId}
                >
                  <span>{h.label}</span>
                  <span>{h.count}건</span>
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section className="an__types fs-card">
          <h2 className="an__title">위험 유형과 발생 시간</h2>
          <div className="an__types-body">
            <ul className="an__typebars">
              {types.map((t) => {
                const n = result.riskByType[t]
                return (
                  <li key={t}>
                    <span>{labels[t]}</span>
                    <span className="an__bar-slot">
                      <span
                        className={`an__bar ${n === maxType ? 'an__bar--accent' : ''}`}
                        style={{ width: `${(n / maxType) * 100}%` }}
                      />
                    </span>
                    <span>{n}건</span>
                  </li>
                )
              })}
            </ul>
            <div className="an__hist">
              <p className="an__hist-title">시간별 위험 이벤트</p>
              <div className="an__hist-bars">
                {result.timeBins.map((v, i) => (
                  <div
                    key={i}
                    className="an__hist-col"
                    title={`${fmtClock(i * binSec)}–${fmtClock((i + 1) * binSec)} · ${v}건`}
                  >
                    <span className={`an__hist-count ${v === 0 ? 'is-zero' : ''}`}>{v}</span>
                    <span className="an__hist-bar" style={{ height: `${(v / maxBin) * 62}px` }} />
                  </div>
                ))}
              </div>
              <div className="an__hist-axis">
                {Array.from({ length: result.timeBins.length + 1 }, (_, i) => {
                  if (binSec % 60 !== 0) return <span key={i}>{fmtClock(i * binSec)}</span>
                  const min = Math.round((i * binSec) / 60)
                  return <span key={i}>{i === 0 || i === result.timeBins.length ? `${min}분` : min}</span>
                })}
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  )
}
