import { useMemo, useState } from 'react'
import { GlobalNav } from '../../components/GlobalNav'
import { StageNav } from '../../components/StageNav'
import { PageHeader } from '../../components/PageHeader'
import { Button } from '../../components/Button'
import { RISK_LABEL as EXAMPLE_RISK_LABEL } from '../../data/labels'
import { fmtClock } from '../../hooks/usePlayback'
import { navigate, paths } from '../../router'
import type { RecommendedAction, RiskType, SimulationResult, Workspace } from '../../types'
import { RiskMap, type RiskSpot } from './RiskMap'
import './analysis.css'

const sign = (n: number, digits = 0) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n).toFixed(digits)}`

/** 권장 조치의 시험 예시 결과 → 위험·작업 시간·처리량 변화 */
function delta(a: RecommendedAction) {
  const { riskEvents, avgTaskSec, throughput } = a.example
  return {
    risk: riskEvents[1] - riskEvents[0],
    time: avgTaskSec[1] - avgTaskSec[0],
    throughput: throughput[1] - throughput[0],
  }
}

/** 실시간 엔진 결과일 때 바뀌는 표시 (시뮬레이션 전용 빌드에서 넘긴다) */
export interface LiveOptions {
  /** 근접 판정 거리 (m) */
  nearM: number
  riskLabel: Record<RiskType, string>
}

/** 시안 "결과 분석" — 요약 · 위험 지도(배치도) · 집중 구역 · 시간대 · 관련 주체 · 개선 우선순위 */
export function ResultPage({ workspace, result, live }: { workspace: Workspace; result: SimulationResult; live?: LiveOptions }) {
  const RISK_LABEL = live?.riskLabel ?? EXAMPLE_RISK_LABEL
  const minutes = Math.round(result.durationSec / 60)
  const types = Object.keys(result.riskByType) as RiskType[]
  const total = result.metrics.riskEvents
  const maxBin = Math.max(1, ...result.timeBins)
  const binSec = result.durationSec / result.timeBins.length
  const peakBin = result.timeBins.indexOf(maxBin)

  const hotspots = useMemo(() => [...result.hotspots].sort((a, b) => b.count - a.count), [result.hotspots])
  const [selected, setSelected] = useState<string | null>(hotspots[0]?.label ?? null)
  const maxHot = Math.max(1, ...hotspots.map((h) => h.count))
  const eventOf = (eventId?: string) => result.events.find((e) => e.id === eventId)

  // 지도에 찍을 지점: 배치도 좌표가 있는 집중 구역만
  const spots: RiskSpot[] = hotspots.flatMap((h) => {
    const pos = eventOf(h.eventId)?.posM
    return pos ? [{ key: h.label, label: h.label, count: h.count, x: pos.x, y: pos.y }] : []
  })

  // 관련 주체: 이벤트마다 함께 기록된 이동 주체 집계
  const actors = useMemo(() => {
    const counts = new Map<string, number>()
    result.events.forEach((e) => e.actors?.forEach((a) => counts.set(a, (counts.get(a) ?? 0) + 1)))
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 5)
  }, [result.events])
  const maxActor = Math.max(1, ...actors.map(([, n]) => n))

  const actions = useMemo(
    () => result.actions.map((a) => ({ a, d: delta(a) })).sort((x, y) => x.d.risk - y.d.risk),
    [result.actions],
  )

  const top = hotspots[0]
  const selectedHot = hotspots.find((h) => h.label === selected)
  const selectedEvents = result.events.filter((e) => e.location === selected)
  if (!selectedEvents.length && selectedHot) selectedEvents.push(...result.events.filter((e) => e.id === selectedHot.eventId))
  const selectedActors = [...new Set(selectedEvents.flatMap((e) => e.actors ?? []))]
  const replay = (eventId?: string) =>
    navigate(paths.simulation(workspace.id) + (eventId ? `?event=${encodeURIComponent(eventId)}` : ''))

  return (
    <div className="page">
      <GlobalNav />
      <StageNav workspace={workspace} stage="results" />
      <PageHeader
        title="결과 분석"
        subtitle={`기준안 · ${minutes}분 실행${live ? ` · 근접 기준 ${live.nearM} m 미만 · 실제 사고 판정 아님` : ''}`}
      >
        {live ? (
          <Button onClick={() => replay()}>기준안 재생</Button>
        ) : (
          <Button variant="primary" onClick={() => navigate(paths.optimal(workspace.id))}>
            최적 운영안 보기
          </Button>
        )}
      </PageHeader>

      <div className="an">
        <dl className="an__kpis" aria-label="실행 요약">
          <div className="an__kpi">
            <dt>
              위험 이벤트
              <small>{types.map((t) => `${RISK_LABEL[t]} ${result.riskByType[t]}`).join(' · ')}</small>
            </dt>
            <dd>
              {total}
              <small>건</small>
            </dd>
          </div>
          <div className="an__kpi">
            <dt>{live ? '평균 이동 시간' : '평균 작업 시간'}</dt>
            <dd>
              {live && !result.metrics.throughput ? '–' : result.metrics.avgTaskSec}
              <small>초</small>
            </dd>
          </div>
          <div className="an__kpi">
            <dt>{live ? '이동 완료' : '처리량'}</dt>
            <dd>
              {result.metrics.throughput}
              <small>건</small>
            </dd>
          </div>
          {live ? (
            <div className="an__kpi">
              <dt>근접 기준</dt>
              <dd>
                {live.nearM}
                <small>m 미만</small>
              </dd>
            </div>
          ) : (
            <div className="an__kpi">
              <dt>평균 대기 시간</dt>
              <dd>
                {result.metrics.avgWaitSec}
                <small>초</small>
              </dd>
            </div>
          )}
        </dl>

        <div className="an__row1">
          <section className="an__card">
            <h2 className="an__title">
              위험 지도<small>배치도 기준</small>
            </h2>
            <RiskMap
              elements={workspace.elements}
              widthM={workspace.plan.widthM}
              heightM={workspace.plan.heightM}
              spots={spots}
              selected={selected}
              onSelect={(k) => setSelected(k)}
            />
          </section>

          <section className="an__card">
            <h2 className="an__title">위험 집중 구역</h2>
            <ol className="an__rank">
              {hotspots.map((h, i) => {
                const on = h.label === selected
                return (
                  <li key={h.label} className={on ? 'is-on' : undefined}>
                    <button className={`an__rank-item ${on ? 'is-on' : ''}`} onClick={() => setSelected(h.label)} aria-pressed={on}>
                      <span className="an__rank-n">{i + 1}</span>
                      <span className="an__rank-name">{h.label}</span>
                      <span className="an__rank-count">{h.count}건</span>
                      <span className="an__meter">
                        <b style={{ width: `${(h.count / maxHot) * 100}%` }} />
                      </span>
                    </button>
                    {on && (
                      <p className="an__rank-detail">
                        {selectedActors.length > 0 ? selectedActors.join(' · ') : '관련 주체 정보 없음'}
                        <button onClick={() => replay(h.eventId)}>시뮬레이션에서 보기 ›</button>
                      </p>
                    )}
                  </li>
                )
              })}
            </ol>
            {top && total > 0 && (
              <p className="an__rank-note">
                위험 이벤트의 <b>{Math.round((top.count / total) * 100)}%</b>가 {top.label}에서 발생했습니다.
              </p>
            )}
            {hotspots.length === 0 && <p className="an__empty">위험 집중 구역이 없습니다.</p>}
          </section>
        </div>

        <div className="an__row2">
          <section className="an__card">
            <h2 className="an__title">
              시간대별 위험<small>{binSec % 60 ? `${Math.round(binSec)}초` : `${binSec / 60}분`} 단위</small>
            </h2>
            <div className="an__hist">
              {result.timeBins.map((v, i) => (
                <div key={i} className={`an__hist-col ${i === peakBin && v > 0 ? 'is-peak' : ''}`} title={`${fmtClock(i * binSec)}–${fmtClock((i + 1) * binSec)} · ${v}건`}>
                  {v > 0 && <span>{v}</span>}
                  <b style={{ height: `${(v / maxBin) * 84}px` }} />
                </div>
              ))}
            </div>
            <div className="an__hist-axis">
              {result.timeBins.map((_, i) => (
                <span key={i}>{i === result.timeBins.length - 1 ? `${Math.round((i * binSec) / 60)}분` : Math.round((i * binSec) / 60)}</span>
              ))}
            </div>
            <p className="an__types">
              {types.map((t) => (
                <span key={t}>
                  {RISK_LABEL[t]}
                  <b>{result.riskByType[t]}</b>
                </span>
              ))}
            </p>
          </section>

          <section className="an__card">
            <h2 className="an__title">관련 주체</h2>
            {actors.length ? (
              <ul className="an__actors">
                {actors.map(([name, n]) => (
                  <li key={name}>
                    <span>{name}</span>
                    <span className="an__actors-count">{n}건</span>
                    <span className="an__meter">
                      <b style={{ width: `${(n / maxActor) * 100}%` }} />
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="an__empty">관련 주체 정보가 없습니다.</p>
            )}
          </section>

          <section className="an__card">
            <h2 className="an__title">개선 우선순위</h2>
            {actions.length === 0 ? (
              <div className="an__empty">
                <p>권장 조치는 아직 계산하지 않습니다. 시뮬레이션에서 이동 주체의 속도를 바꿔 시험해 볼 수 있습니다.</p>
                <Button size="sm" onClick={() => replay()}>
                  속도 변경 시험하기
                </Button>
              </div>
            ) : (
            <>
            <table className="an__table">
              <thead>
                <tr>
                  <th>권장 조치</th>
                  <th>위험</th>
                  <th>작업 시간</th>
                  <th>처리량</th>
                </tr>
              </thead>
              <tbody>
                {actions.map(({ a, d }) => (
                  <tr key={a.id}>
                    <td>
                      {a.title}
                      <small>
                        {a.tag}
                        {a.eventId ? ` · ${a.eventId}` : ''}
                      </small>
                    </td>
                    <td className="is-strong">{sign(d.risk)}건</td>
                    <td className={Math.abs(d.time) < 0.5 ? 'is-minor' : ''}>{sign(d.time, 1)}초</td>
                    <td className={d.throughput === 0 ? 'is-minor' : ''}>{sign(d.throughput)}건</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="an__table-note">시험 예시 기준 추정치 · 위험 감소가 큰 순</p>
            </>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
