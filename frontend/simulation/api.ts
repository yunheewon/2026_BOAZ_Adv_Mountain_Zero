import type { FloorPlan, LayoutElement, SimulationResult } from '../src/types'
export { uploadFloorPlan } from '../src/api/forksight'

export interface LiveResult extends SimulationResult {
  interactionMode?: 'predictive' | 'observe' | 'avoid'
  motion?: Record<string, [speedMps: number, state: string, direction: string, loaded: boolean, stoppingDistanceM: number][]>
  isExample: false
  dt: number
  nearM: number
  areas: { x: number; y: number; label: string; count: number; eventId: string }[]
  tracks: Record<string, [number, number, number][]>
  routes: Record<string, { at: number; points: [number, number][] }[]>
}

export function isLive(result: SimulationResult): result is LiveResult {
  return !result.isExample && 'tracks' in result
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

// The original run button passes the workspace ID. Include its current dimensions.
export const plans = new Map<string, FloorPlan>()

export function runBaselineSimulation(id: string, elements: LayoutElement[], durationMin: number) {
  const plan = plans.get(id)
  if (!plan) throw new Error('작업장 크기를 확인할 수 없습니다.')
  return simulate(plan, elements, durationMin)
}

export async function simulate(
  plan: FloorPlan,
  elements: LayoutElement[],
  durationMin: number,
): Promise<LiveResult> {
  const { widthM, heightM, gridM } = plan
  const response = await fetch(API_BASE_URL + '/api/v1/simulations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ widthM, heightM, gridM, elements, durationMin, interactionMode: 'predictive' }),
  }).catch(() => { throw new Error('시뮬레이션 서버에 연결할 수 없습니다. FastAPI 실행 상태를 확인하세요.') })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(typeof body.detail === 'string' ? body.detail : '배치 크기와 실행 조건을 확인하세요.')
  }
  return response.json()
}
