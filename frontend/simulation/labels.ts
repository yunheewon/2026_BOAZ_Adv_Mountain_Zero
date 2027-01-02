import type { RiskType } from '../src/types'

/** 실시간 엔진은 실제 사고를 판정하지 않는다. 점유가 겹친 경우만 따로 표시한다. */
export const LIVE_RISK_LABEL: Record<RiskType, string> = { near: '근접', contact: '점유 겹침', collision: '충돌' }
