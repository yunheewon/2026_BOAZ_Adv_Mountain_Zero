import { useEffect, useMemo, useRef, useState } from 'react'
import baselineScene from '../../assets/figma/scenes/baseline.png'
import optimalScene from '../../assets/figma/scenes/optimal.png'
import { GlobalNav } from '../../components/GlobalNav'
import { StageNav } from '../../components/StageNav'
import { PageHeader } from '../../components/PageHeader'
import { Button } from '../../components/Button'
import { Menu } from '../../components/Menu'
import { Caret } from '../../components/Caret'
import { SceneAnchor, SceneViewport } from '../../components/SceneViewport'
import { DEFAULT_CAMERA, type Camera } from '../../components/camera'
import { RiskMarker } from '../../components/RiskMarker'
import { fetchOptimalPlan } from '../../api/forksight'
import { fmtClock, usePlayback } from '../../hooks/usePlayback'
import { navigate, paths } from '../../router'
import type { Metrics, OptimalPlan, RecommendedAction, RiskEvent, RiskType, SimulationResult, Workspace } from '../../types'
import { PlaybackBar } from './PlaybackBar'
import { TrialWindow } from './TrialWindow'
import { RISK_LABEL } from '../../data/labels'
import './simulation.css'

type Filter = 'all' | RiskType
type View = 'overview' | 'cross' | 'dock'

const VIEWS: Record<View, { label: string; camera: Camera }> = {
  overview: { label: '전체 3D', camera: DEFAULT_CAMERA },
  cross: { label: '중앙 교차로', camera: { zoom: 2.2, fx: 0.507, fy: 0.472 } },
  dock: { label: '도크 구역', camera: { zoom: 2, fx: 0.16, fy: 0.48 } },
}

/** 위험 이벤트 마커가 보이는 시간 범위 (초) */
const MARKER_BEFORE = 2
const MARKER_AFTER = 15

const FILTERS: Filter[] = ['all', 'near', 'contact', 'collision']

/** 시험 예시 결과로 만든 예상 효과 문구 (예: 위험 −2건 · 작업 시간 +1.4초) */
function effectText(a: RecommendedAction) {
  const risk = a.example.riskEvents[1] - a.example.riskEvents[0]
  const time = a.example.avgTaskSec[1] - a.example.avgTaskSec[0]
  const sign = (n: number) => (n > 0 ? '+' : n < 0 ? '−' : '±')
  return `위험 ${sign(risk)}${Math.abs(risk)}건 · 작업 시간 ${sign(time)}${Math.abs(time).toFixed(1)}초`
}

/** 시안 "시뮬레이션 · 우측 패널" — 상단 실행 요약 + 영상 + 이벤트 중심 패널 (+ 07/07a 시험 창) */
export function SimulationPage({ workspace, result, variant }: { workspace: Workspace; result: SimulationResult; variant: 'baseline' | 'optimal' }) {
  const isOptimal = variant === 'optimal'
  const [optimal, setOptimal] = useState<OptimalPlan | null>(null)
  const events: RiskEvent[] = useMemo(
    () => (isOptimal ? (optimal?.events ?? []) : result.events),
    [isOptimal, optimal, result.events],
  )
  const playback = usePlayback(result.durationSec, isOptimal ? 0 : 134)
  const [filter, setFilter] = useState<Filter>('all')
  const [selectedId, setSelectedId] = useState<string | null>(isOptimal ? null : 'E-02')
  const [camera, setCamera] = useState<Camera>(DEFAULT_CAMERA)
  const [view, setView] = useState<View>('overview')
  const [trialId, setTrialId] = useState<string | null>(null)
  const listRef = useRef<HTMLUListElement>(null)

  useEffect(() => {
    if (isOptimal) fetchOptimalPlan(result).then(setOptimal)
  }, [isOptimal, result])

  const visibleEvents = useMemo(
    () => events.filter((e) => filter === 'all' || e.type === filter),
    [events, filter],
  )

  const jumpTo = (ev: RiskEvent) => {
    setSelectedId(ev.id)
    playback.pause()
    playback.seek(ev.timeSec)
    setCamera({ zoom: 1.8, fx: ev.pos.x, fy: ev.pos.y })
  }

  // 재생 중에는 지나간 마지막 이벤트를 자동으로 선택, 멈춰 있으면 사용자가 고른 이벤트
  const passedId = [...events].reverse().find((e) => playback.t >= e.timeSec)?.id ?? null
  const activeId = playback.playing ? passedId : selectedId
  const togglePlayback = () => {
    if (playback.playing) setSelectedId(passedId)
    playback.toggle()
  }

  const activeIndex = visibleEvents.findIndex((e) => e.id === activeId)
  const step = (dir: 1 | -1) => {
    if (!visibleEvents.length) return
    const next = activeIndex < 0 ? (dir === 1 ? 0 : visibleEvents.length - 1) : activeIndex + dir
    if (next >= 0 && next < visibleEvents.length) jumpTo(visibleEvents[next])
  }
  const stepRef = useRef(step)
  useEffect(() => {
    stepRef.current = step
  })

  // ← / → 로 이전·다음 이벤트 (입력칸에 있을 때는 무시)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement
      if (el.closest('input, textarea, select, [contenteditable="true"]')) return
      if (e.key === 'ArrowRight') stepRef.current(1)
      else if (e.key === 'ArrowLeft') stepRef.current(-1)
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // 선택된 이벤트가 목록 밖에 있으면 보이도록 스크롤
  useEffect(() => {
    listRef.current?.querySelector('.is-open')?.scrollIntoView({ block: 'nearest' })
  }, [activeId])

  const metrics: Metrics | undefined = isOptimal ? optimal?.optimal : result.metrics
  const eventActions = (id: string) => result.actions.filter((a) => a.eventId === id)
  const commonActions = result.actions.filter((a) => !a.eventId)
  const openTrial = (id: string) => {
    playback.pause()
    setTrialId(id)
  }

  const markers = events.filter(
    (e) => e.id === activeId || (playback.t >= e.timeSec - MARKER_BEFORE && playback.t <= e.timeSec + MARKER_AFTER),
  )
  const trialAction = result.actions.find((a) => a.id === trialId)
  return (
    <div className="page">
      <GlobalNav />
      <StageNav workspace={workspace} stage="simulation" />
      <PageHeader title="시뮬레이션" subtitle={isOptimal ? '최적안' : undefined}>
        {isOptimal && <Button onClick={() => navigate(paths.simulation(workspace.id))}>기준안 보기</Button>}
      </PageHeader>

      <div className="sim">
        <div className="sim__left">
        <dl className="sim__kpis" aria-label="실행 요약">
          {(
            [
              ['위험 이벤트', events.length, '건'],
              ['평균 작업 시간', metrics?.avgTaskSec, '초'],
              ['처리량', metrics?.throughput, '건'],
              ['평균 대기 시간', metrics?.avgWaitSec, '초'],
            ] as const
          ).map(([label, value, unit]) => (
            <div key={label} className="sim__kpi">
              <dt>{label}</dt>
              <dd>
                {value ?? '–'}
                <small>{unit}</small>
              </dd>
            </div>
          ))}
        </dl>
        <div className="sim__stage">
          <SceneViewport
            className="sim__scene"
            src={isOptimal ? optimalScene : baselineScene}
            imageWidth={1672}
            imageHeight={941}
            alt={isOptimal ? '최적안 시뮬레이션 장면' : '기준안 시뮬레이션 장면'}
            camera={camera}
            onCameraChange={(c) => {
              setCamera(c)
              setView('overview')
            }}
          >
            {markers.map((ev) => (
              <SceneAnchor key={ev.id} x={ev.pos.x} y={ev.pos.y}>
                <RiskMarker id={ev.id} active={ev.id === activeId} onClick={() => jumpTo(ev)} />
              </SceneAnchor>
            ))}
          </SceneViewport>

          <Menu<View>
            className="sim__view"
            value={view}
            items={(Object.keys(VIEWS) as View[]).map((v) => ({ value: v, label: VIEWS[v].label }))}
            onSelect={(v) => {
              setView(v)
              setCamera(VIEWS[v].camera)
            }}
            trigger={({ toggle }) => (
              <button className="sim__view-btn" onClick={toggle} aria-label="카메라 시점">
                {VIEWS[view].label}
                <Caret size={12} />
              </button>
            )}
          />
          <div className="sim__camera" aria-label="카메라">
            <button onClick={() => setCamera((c) => ({ ...c, zoom: Math.min(4, c.zoom * 1.25) }))} aria-label="확대">
              +
            </button>
            <button onClick={() => setCamera((c) => ({ ...c, zoom: Math.max(1, c.zoom / 1.25) }))} aria-label="축소">
              −
            </button>
            <button
              onClick={() => {
                setCamera(DEFAULT_CAMERA)
                setView('overview')
              }}
              aria-label="시점 초기화"
              title="시점 초기화 (더블클릭)"
            >
              ⤢
            </button>
          </div>

          <div className="sim__playback">
            <PlaybackBar
              t={playback.t}
              duration={result.durationSec}
              playing={playback.playing}
              speed={playback.speed}
              onToggle={togglePlayback}
              onSeek={playback.seek}
              onRestart={playback.restart}
              onSpeed={playback.setSpeed}
              events={events}
            />
          </div>

          {trialAction && (
            <TrialWindow
              key={trialAction.id}
              result={result}
              action={trialAction}
              onClose={() => setTrialId(null)}
            />
          )}
        </div>

        </div>

        <aside className="sim__panel">
          <div className="sim__panel-head">
            <h2 className="sim__panel-title">위험 이벤트</h2>
            <div className="sim__stepper">
              <button onClick={() => step(-1)} disabled={activeIndex <= 0} aria-label="이전 이벤트" title="이전 이벤트 (←)">
                ‹
              </button>
              <span>
                {activeIndex >= 0 ? activeIndex + 1 : '–'} / {visibleEvents.length}
              </span>
              <button
                onClick={() => step(1)}
                disabled={activeIndex >= visibleEvents.length - 1}
                aria-label="다음 이벤트"
                title="다음 이벤트 (→)"
              >
                ›
              </button>
            </div>
          </div>
          <div className="sim__tabs" role="tablist" aria-label="위험 유형">
            {FILTERS.map((f) => (
              <button
                key={f}
                role="tab"
                aria-selected={filter === f}
                className={filter === f ? 'is-active' : ''}
                onClick={() => setFilter(f)}
              >
                {f === 'all' ? '전체' : RISK_LABEL[f]} {f === 'all' ? events.length : events.filter((e) => e.type === f).length}
              </button>
            ))}
          </div>

          <ul className="sim__events" ref={listRef}>
            {visibleEvents.map((ev) => {
              const open = ev.id === activeId
              const past = !open && ev.timeSec + MARKER_AFTER < playback.t
              const actions = isOptimal ? [] : eventActions(ev.id)
              return (
                <li key={ev.id} className={`sim__event ${open ? 'is-open' : ''} ${past ? 'is-past' : ''}`}>
                  <button className="sim__event-row" onClick={() => jumpTo(ev)} title={`${fmtClock(ev.timeSec)}으로 이동`}>
                    <span className="sim__event-id">{ev.id}</span>
                    <span className="sim__event-time">{fmtClock(ev.timeSec)}</span>
                    <span className="sim__event-loc">{ev.location}</span>
                    <span className={`sim__event-type ${ev.type !== 'near' ? 'is-severe' : ''}`}>{RISK_LABEL[ev.type]}</span>
                  </button>
                  {open && ev.actors && (
                    <p className="sim__event-actors">
                      {ev.actors.join(' · ')} {ev.type === 'near' ? '근접' : RISK_LABEL[ev.type]}
                    </p>
                  )}
                  {open &&
                    actions.map((a) => (
                      <div key={a.id} className="sim__event-action">
                        <div>
                          <p className="sim__action-title">{a.title}</p>
                          <p className="sim__action-effect">{effectText(a)}</p>
                        </div>
                        <Button variant="primary" size="sm" onClick={() => openTrial(a.id)}>
                          시험
                        </Button>
                      </div>
                    ))}
                </li>
              )
            })}
            {visibleEvents.length === 0 && (
              <li className="sim__none">{isOptimal && !optimal ? '불러오는 중…' : '해당 유형의 이벤트가 없습니다.'}</li>
            )}
          </ul>

          {isOptimal ? (
            <section className="sim__common">
              <h3 className="sim__common-title">모델이 변경한 조건</h3>
              <dl className="sim__changes">
                {optimal?.changes.map((c) => (
                  <div key={c.label}>
                    <dt>{c.label}</dt>
                    <dd>{c.value}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ) : (
            commonActions.length > 0 && (
              <section className="sim__common">
                <h3 className="sim__common-title">공통 권장 조치</h3>
                <ul className="sim__common-list">
                  {commonActions.map((a) => (
                    <li key={a.id} className={`sim__common-item ${trialId === a.id ? 'is-on' : ''}`}>
                      <div>
                        <p className="sim__action-title">{a.title}</p>
                        <p className="sim__action-effect">{effectText(a)}</p>
                      </div>
                      <button className="sim__try" onClick={() => openTrial(a.id)}>
                        시험
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )
          )}

          <div className="sim__panel-foot">
            <a href={`#${isOptimal ? paths.optimal(workspace.id) : paths.results(workspace.id)}`} className="sim__next">
              {isOptimal ? '최적 운영안 보기' : '결과 분석 보기'}
              <svg width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden>
                <path d="M4 10h11m-4.5-4.5L15 10l-4.5 4.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </a>
          </div>
        </aside>
      </div>
    </div>
  )
}
