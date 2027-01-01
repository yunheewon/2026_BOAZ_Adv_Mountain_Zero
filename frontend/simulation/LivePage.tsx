import { useState } from 'react'
import { simulate, type LiveResult } from './api'
import { speedKmh } from './motion'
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
import '../src/pages/simulation/simulation.css'

const filters = { all: '전체', near: '근접', contact: '점유 겹침' }

export function LivePage({ workspace, result, eventId }: {
  workspace: Workspace; result: LiveResult; eventId: string | null
}) {
  const initial = result.events.find(e => e.id === eventId)
  const clock = usePlayback(result.durationSec, initial?.timeSec)
  const [camera, setCamera] = useState(DEFAULT_CAMERA)
  const [filter, setFilter] = useState('all')
  const [selected, setSelected] = useState(initial?.id)
  const movers = workspace.elements.filter(e => Object.hasOwn(result.tracks, e.id))
  const [id, setId] = useState(movers[0].id)
  const [showRoute, setShowRoute] = useState(true)
  const target = movers.find(e => e.id === id)!
  const speed = speedKmh(target)
  const [limit, setLimit] = useState<number | null>(null)
  const value = limit ?? (speed === 1 ? 2 : Math.max(1, Math.round(speed * 0.65)))
  const [trial, setTrial] = useState<LiveResult | null>(null)
  const [testing, setTesting] = useState(false)
  const [error, setError] = useState('')
  const [preview, setPreview] = useState(false)
  const active = preview && trial ? trial : result
  const events = active.events.filter(e => filter === 'all' || e.type === filter)
  const markers = events.filter(e => Math.abs(e.timeSec - clock.t) < 1)
  const jump = (ev: RiskEvent) => {
    clock.pause()
    clock.seek(ev.timeSec)
    setSelected(ev.id)
    setCamera({ zoom: 1.7, fx: ev.pos.x, fy: ev.pos.y })
  }
  const resetTrial = () => {
    setTrial(null)
    setPreview(false)
    setError('')
    setSelected(undefined)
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
  return (
    <div className="page">
      <GlobalNav />
      <StageNav workspace={workspace} stage="simulation" />
      <PageHeader title="시뮬레이션" subtitle={workspace.name + '  |  ' + (preview ? '속도 시험안' : '기준안') + (active.interactionMode === 'predictive' ? ' · 2D 예측 주행' : ' · 2D 관찰 모드')}>
        <Button onClick={() => navigate(paths.results(workspace.id))}>기준안 결과 분석</Button>
      </PageHeader>
      <div className="sim live">
        <div className="sim__stage">
          <MapViewport className="sim__scene" alt="작업장 이동 재생"
            imageWidth={workspace.plan.widthM} imageHeight={workspace.plan.heightM}
            camera={camera} onCameraChange={setCamera}>
            <LiveMap workspace={workspace} result={active} time={clock.t} routeId={showRoute ? id : undefined} />
            {markers.map(ev =>
              <SceneAnchor key={ev.id} x={ev.pos.x} y={ev.pos.y}>
                <RiskMarker id={ev.id} active={ev.id === selected} onClick={() => jump(ev)} />
              </SceneAnchor>)}
          </MapViewport>
          <div className="live-tools">
            <select aria-label="이동 주체" value={id} disabled={testing} onChange={e => {
              resetTrial()
              setId(e.target.value)
              setLimit(null)
            }}>{movers.map(m => <option key={m.id} value={m.id}>{m.label}</option>)}</select>
            <button aria-pressed={showRoute} onClick={() => setShowRoute(!showRoute)}>
              {showRoute ? '경로 숨기기' : '자동 경로 보기'}
            </button>
            <span>{preview ? '시험안' : '기준안'} · {preview ? value : speed} km/h</span>
          </div>
          <div className="sim__camera">
            <button aria-label="확대" onClick={() => setCamera({ ...camera, zoom: Math.min(4, camera.zoom * 1.25) })}>+</button>
            <button aria-label="축소" onClick={() => setCamera({ ...camera, zoom: Math.max(1, camera.zoom / 1.25) })}>−</button>
            <button aria-label="시점 초기화" onClick={() => setCamera(DEFAULT_CAMERA)}>⤢</button>
          </div>
          <div className="sim__playback">
            <PlaybackBar t={clock.t} duration={active.durationSec} playing={clock.playing} speed={clock.speed}
              onToggle={clock.toggle} onSeek={clock.seek} onRestart={clock.restart} onSpeed={clock.setSpeed} events={events} />
          </div>
        </div>
        <aside className="sim__panel fs-card">
          <h2 className="fs-card__title">위험 이벤트 · {events.length}건</h2>
          <p className="live-note">임시 기준 {result.nearM} m 미만 · 점유 겹침은 실제 사고 판정이 아닙니다.</p>
          <div className="sim__filters">
            {Object.entries(filters).map(([key, label]) =>
              <button key={key} aria-pressed={filter === key} className={filter === key ? 'is-active' : ''}
                onClick={() => setFilter(key)}>{label}</button>)}
          </div>
          <ul className="sim__events">
            {events.map(ev =>
              <li key={ev.id}>
                <button className={'sim__event' + (ev.id === selected ? ' is-selected' : '')} onClick={() => jump(ev)}>
                  <span className="sim__event-id">{ev.id}</span><span>{fmtClock(ev.timeSec)}</span>
                  <span>{ev.type === 'near' ? '근접' : '점유 겹침'}</span><span>{ev.location}</span>
                </button>
              </li>)}
            {!events.length && <li className="sim__none">해당 이벤트가 없습니다.</li>}
          </ul>
          <div className="live-test">
            <h2 className="fs-card__title">속도 변경 시험 · {target.label}</h2>
            <p className="live-note">왼쪽에서 이동 주체를 선택하세요. 같은 경로로 다시 계산합니다.</p>
            <div className="live-speed">
              <span>{speed} →</span>
              <input type="number" aria-label="시험 속도" min={1} max={25} step={0.01} value={value || ''} disabled={testing}
                onChange={e => { resetTrial(); setLimit(Number(e.target.value)) }} />
              <span>km/h</span>
              <Button variant="primary" onClick={compare} disabled={testing || value === speed || value < 1 || value > 25}>
                {testing ? '계산 중…' : '시험 실행'}
              </Button>
            </div>
            {error && <p role="alert">{error}</p>}
            {trial && <>
              <dl>
                <div><dt>위험 이벤트</dt><dd>{result.metrics.riskEvents} → {trial.metrics.riskEvents}건</dd></div>
                <div><dt>평균 이동 시간</dt><dd>{result.metrics.throughput ? result.metrics.avgTaskSec : '–'} → {trial.metrics.throughput ? trial.metrics.avgTaskSec : '–'}초</dd></div>
                <div><dt>이동 완료</dt><dd>{result.metrics.throughput} → {trial.metrics.throughput}건</dd></div>
              </dl>
              <Button onClick={() => { clock.pause(); setSelected(undefined); setPreview(!preview) }}>
                {preview ? '기준안 보기' : '시험안 보기'}
              </Button>
            </>}
          </div>
        </aside>
      </div>
    </div>
  )
}
