import { useEffect, useRef, useState } from 'react'
import { simulate, type LiveResult } from './api'
import { Button } from '../src/components/Button'
import { GlobalNav } from '../src/components/GlobalNav'
import { StageNav } from '../src/components/StageNav'
import { PageHeader } from '../src/components/PageHeader'
import { SceneAnchor } from '../src/components/SceneViewport'
import { MapViewport } from './MapViewport'
import { DEFAULT_CAMERA } from '../src/components/camera'
import { RiskMarker } from '../src/components/RiskMarker'
import { fmtClock, usePlayback } from '../src/hooks/usePlayback'
import { navigate, paths } from '../src/router'
import type { RiskEvent, Workspace } from '../src/types'
import { LiveMap } from './LiveMap'
import { PlaybackBar } from '../src/pages/simulation/PlaybackBar'
import { LIVE_RISK_LABEL } from './labels'
import '../src/pages/simulation/simulation.css'
import './live.css'

type Filter = 'all' | 'near' | 'contact'
const FILTERS: Filter[] = ['all', 'near', 'contact']

/** 실시간 엔진 결과 재생 — 예시 시뮬레이션 화면과 같은 구성 (위 요약 · 재생 영역 · 오른쪽 이벤트 패널) */
export function LivePage({ workspace, result, eventId }: {
  workspace: Workspace; result: LiveResult; eventId: string | null
}) {
  const initial = result.events.find(e => e.id === eventId)
  const clock = usePlayback(result.durationSec, initial?.timeSec)
  const [camera, setCamera] = useState(DEFAULT_CAMERA)
  const [filter, setFilter] = useState<Filter>('all')
  const [selectedId, setSelectedId] = useState<string | null>(initial?.id ?? null)
  const movers = workspace.elements.filter(e => Object.hasOwn(result.tracks, e.id))
  const [id, setId] = useState(movers[0].id)
  const [showRoute, setShowRoute] = useState(true)
  const target = movers.find(e => e.id === id)!
  const speed = target.maxSpeedKmh ?? (['worker', 'agv'].includes(target.type) ? 4 : 8)
  const [limit, setLimit] = useState<number | null>(null)
  const value = limit ?? (speed === 1 ? 2 : Math.max(1, Math.round(speed * 0.65)))
  const [trial, setTrial] = useState<LiveResult | null>(null)
  const [testing, setTesting] = useState(false)
  const [error, setError] = useState('')
  const [preview, setPreview] = useState(false)
  const listRef = useRef<HTMLUListElement>(null)

  const active = preview && trial ? trial : result
  const events = active.events
  const visible = events.filter(e => filter === 'all' || e.type === filter)
  // 재생 중에는 방금 지난 이벤트를 따라가고, 멈추면 사용자가 고른 이벤트를 보여준다
  const passedId = [...visible].reverse().find(e => clock.t >= e.timeSec)?.id ?? null
  const activeId = clock.playing ? passedId : selectedId
  const activeIndex = visible.findIndex(e => e.id === activeId)
  const markers = events.filter(e => e.id === activeId || Math.abs(e.timeSec - clock.t) < 1)

  useEffect(() => {
    listRef.current?.querySelector('.is-open')?.scrollIntoView({ block: 'nearest' })
  }, [activeId])

  const jump = (ev: RiskEvent) => {
    clock.pause()
    clock.seek(ev.timeSec)
    setSelectedId(ev.id)
    setCamera({ zoom: 1.7, fx: ev.pos.x, fy: ev.pos.y })
  }
  const step = (dir: 1 | -1) => {
    const next = visible[activeIndex < 0 ? (dir > 0 ? 0 : visible.length - 1) : activeIndex + dir]
    if (next) jump(next)
  }
  const toggle = () => {
    if (clock.playing) setSelectedId(passedId)
    clock.toggle()
  }
  const resetTrial = () => {
    setTrial(null)
    setPreview(false)
    setError('')
    setSelectedId(null)
  }
  async function compare() {
    clock.pause()
    setTesting(true)
    resetTrial()
    try {
      const elements = workspace.elements.map(e => e.id === id ? { ...e, maxSpeedKmh: value } : e)
      setTrial(await simulate(workspace.plan, elements, result.durationSec / 60))
    } catch (e) {
      setError(e instanceof Error ? e.message : '시험 실행에 실패했습니다.')
    } finally {
      setTesting(false)
    }
  }

  const m = active.metrics
  return (
    <div className="page">
      <GlobalNav />
      <StageNav workspace={workspace} stage="simulation" />
      <PageHeader title="시뮬레이션" subtitle={preview ? `속도 시험안 · ${target.label} ${value} km/h` : undefined} />

      <div className="sim live">
        <div className="sim__left">
          <dl className="sim__kpis" aria-label="실행 요약">
            {([
              ['위험 이벤트', m.riskEvents, '건'],
              ['평균 이동 시간', m.throughput ? m.avgTaskSec : '–', '초'],
              ['이동 완료', m.throughput, '건'],
              ['근접 기준', active.nearM, 'm 미만'],
            ] as const).map(([label, v, unit]) => (
              <div key={label} className="sim__kpi">
                <dt>{label}</dt>
                <dd>{v}<small>{unit}</small></dd>
              </div>
            ))}
          </dl>

          <div className="sim__stage live__stage">
            <div className="live__tools">
              <select aria-label="이동 주체" value={id} disabled={testing} onChange={e => {
                resetTrial()
                setId(e.target.value)
                setLimit(null)
              }}>
                {movers.map(mv => <option key={mv.id} value={mv.id}>{mv.label}</option>)}
              </select>
              <button className={showRoute ? 'is-on' : ''} aria-pressed={showRoute} onClick={() => setShowRoute(!showRoute)}>
                {showRoute ? '경로 숨기기' : '경로 보기'}
              </button>
              <span>{preview ? value : speed} km/h</span>
            </div>
            <div className="sim__camera">
              <button aria-label="확대" onClick={() => setCamera({ ...camera, zoom: Math.min(4, camera.zoom * 1.25) })}>+</button>
              <button aria-label="축소" onClick={() => setCamera({ ...camera, zoom: Math.max(1, camera.zoom / 1.25) })}>−</button>
              <button aria-label="시점 초기화" onClick={() => setCamera(DEFAULT_CAMERA)}>⤢</button>
            </div>
            <MapViewport className="live__scene" alt="작업장 이동 재생"
              imageWidth={workspace.plan.widthM} imageHeight={workspace.plan.heightM}
              camera={camera} onCameraChange={setCamera}>
              <LiveMap workspace={workspace} result={active} time={clock.t} routeId={showRoute ? id : undefined} />
              {markers.map(ev =>
                <SceneAnchor key={ev.id} x={ev.pos.x} y={ev.pos.y}>
                  <RiskMarker id={ev.id} active={ev.id === activeId} onClick={() => jump(ev)} />
                </SceneAnchor>)}
            </MapViewport>
            <div className="live__playback">
              <PlaybackBar t={clock.t} duration={active.durationSec} playing={clock.playing} speed={clock.speed}
                onToggle={toggle} onSeek={clock.seek} onRestart={clock.restart} onSpeed={clock.setSpeed} events={visible} />
            </div>
          </div>
        </div>

        <aside className="sim__panel">
          <div className="sim__panel-head">
            <h2 className="sim__panel-title">위험 이벤트</h2>
            <div className="sim__stepper">
              <button onClick={() => step(-1)} disabled={activeIndex === 0 || !visible.length} aria-label="이전 이벤트">‹</button>
              <span>{activeIndex >= 0 ? activeIndex + 1 : '–'} / {visible.length}</span>
              <button onClick={() => step(1)} disabled={activeIndex >= visible.length - 1} aria-label="다음 이벤트">›</button>
            </div>
          </div>
          <div className="sim__tabs" role="tablist" aria-label="위험 유형">
            {FILTERS.map(f => (
              <button key={f} role="tab" aria-selected={filter === f} className={filter === f ? 'is-active' : ''}
                onClick={() => setFilter(f)}>
                {f === 'all' ? '전체' : LIVE_RISK_LABEL[f]} {f === 'all' ? events.length : events.filter(e => e.type === f).length}
              </button>
            ))}
          </div>

          <ul className="sim__events" ref={listRef}>
            {visible.map(ev => {
              const open = ev.id === activeId
              const past = !open && ev.timeSec + 15 < clock.t
              const gap = (ev as RiskEvent & { clearanceM?: number }).clearanceM
              return (
                <li key={ev.id} className={`sim__event ${open ? 'is-open' : ''} ${past ? 'is-past' : ''}`}>
                  <button className="sim__event-row" onClick={() => jump(ev)} title={`${fmtClock(ev.timeSec)}으로 이동`}>
                    <span className="sim__event-id">{ev.id}</span>
                    <span className="sim__event-time">{fmtClock(ev.timeSec)}</span>
                    <span className="sim__event-loc">{ev.location}</span>
                    <span className={`sim__event-type ${ev.type !== 'near' ? 'is-severe' : ''}`}>{LIVE_RISK_LABEL[ev.type]}</span>
                  </button>
                  {open && gap !== undefined && (
                    <p className="sim__event-actors">최소 간격 {gap.toFixed(2)} m</p>
                  )}
                </li>
              )
            })}
            {!visible.length && <li className="sim__none">해당 유형의 이벤트가 없습니다.</li>}
          </ul>

          <section className="sim__common live__test">
            <h3 className="sim__common-title">속도 변경 시험 · {target.label}</h3>
            <div className="live__speed">
              <span>{speed} →</span>
              <input type="number" aria-label="시험 속도" min={1} max={25} value={value || ''} disabled={testing}
                onChange={e => { resetTrial(); setLimit(Number(e.target.value)) }} />
              <span>km/h</span>
              <Button variant="primary" size="sm" onClick={compare} disabled={testing || value === speed || value < 1 || value > 25}>
                {testing ? '계산 중…' : '시험 실행'}
              </Button>
            </div>
            {error && <p className="live__error" role="alert">{error}</p>}
            {trial && (
              <>
                <dl className="sim__changes">
                  <div><dt>위험 이벤트</dt><dd>{result.metrics.riskEvents} → {trial.metrics.riskEvents}건</dd></div>
                  <div><dt>평균 이동 시간</dt><dd>{result.metrics.throughput ? result.metrics.avgTaskSec : '–'} → {trial.metrics.throughput ? trial.metrics.avgTaskSec : '–'}초</dd></div>
                  <div><dt>이동 완료</dt><dd>{result.metrics.throughput} → {trial.metrics.throughput}건</dd></div>
                </dl>
                <button className="sim__try live__switch" onClick={() => { clock.pause(); setSelectedId(null); setPreview(!preview) }}>
                  {preview ? '기준안 보기' : '시험안 보기'}
                </button>
              </>
            )}
            {!trial && !error && <p className="live__note">재생 영역 왼쪽 위에서 이동 주체를 고르세요. 같은 경로로 다시 계산합니다.</p>}
          </section>

          <div className="sim__panel-foot">
            <a href={`#${paths.results(workspace.id)}`} className="sim__next" onClick={e => { e.preventDefault(); navigate(paths.results(workspace.id)) }}>
              결과 분석 보기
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
