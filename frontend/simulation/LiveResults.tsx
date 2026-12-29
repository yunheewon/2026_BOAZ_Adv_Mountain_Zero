import { useMemo } from 'react'
import { ResultPage } from '../src/pages/analysis/ResultPage'
import type { LayoutElement, SimulationResult, Workspace } from '../src/types'
import type { LiveResult } from './api'
import { LIVE_RISK_LABEL } from './labels'

/** 고정 요소 중 지점에 가장 가까운 것의 이름 (집중 구역 이름에 쓴다) */
function nearestLabel(elements: LayoutElement[], movers: Set<string>, x: number, y: number) {
  let best: { label: string; d: number } | null = null
  for (const el of elements) {
    if (movers.has(el.id) || !el.label) continue
    const dx = Math.max(el.x - x, 0, x - (el.x + el.w))
    const dy = Math.max(el.y - y, 0, y - (el.y + el.h))
    const d = Math.hypot(dx, dy)
    if (!best || d < best.d) best = { label: el.label, d }
  }
  return best && best.d < 6 ? best.label : null
}

/** 실시간 엔진 결과를 결과 분석 화면 형식으로 바꿔 같은 화면을 쓴다 */
export function LiveResults({ workspace, result }: { workspace: Workspace; result: LiveResult }) {
  const adapted = useMemo<SimulationResult>(() => {
    const { widthM, heightM } = workspace.plan
    const movers = new Set(Object.keys(result.tracks))
    const events = result.events.map(ev => ({
      ...ev,
      posM: { x: ev.pos.x * widthM, y: ev.pos.y * heightM },
      actors: ev.location.split(' · ').map(s => s.trim()),
    }))
    const used = new Map<string, number>()
    const hotspots = result.areas.map(a => {
      const base = nearestLabel(workspace.elements, movers, a.x * widthM, a.y * heightM)
      let label = base ? `${base} 부근` : a.label
      const n = (used.get(label) ?? 0) + 1
      used.set(label, n)
      if (n > 1) label += ` ${n}`
      return { label, count: a.count, eventId: a.eventId }
    })
    const riskByType = Object.fromEntries(
      Object.entries(result.riskByType).filter(([t, n]) => n > 0 || t !== 'collision'),
    ) as SimulationResult['riskByType']
    return { ...result, events, riskByType, hotspots: hotspots.slice(0, 5) }
  }, [workspace, result])

  return <ResultPage workspace={workspace} result={adapted} live={{ nearM: result.nearM, riskLabel: LIVE_RISK_LABEL }} />
}
