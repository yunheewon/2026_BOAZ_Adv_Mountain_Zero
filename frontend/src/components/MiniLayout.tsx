import type { ElementType, LayoutElement } from '../types'
import { CATALOG_BY_TYPE } from '../data/catalog'
import { useTheme } from '../theme'

const FILL: Partial<Record<ElementType, string>> = {
  vehicleAisle: '#eef2f7',
  walkway: '#eaf5ff',
  crossing: '#f6f0d8',
  shelf: '#d7e8f8',
  dock: '#f2f5f9',
  machine: '#f2f5f9',
  forklift: '#f4a62a',
  truck: '#cfd8e3',
  worker: '#2b8a3e',
  wall: '#5b6b80',
}

const STROKE: Partial<Record<ElementType, string>> = {
  shelf: '#2769b9',
  dock: '#c9d3df',
  machine: '#dde5ef',
}

// 다크 모드용 (배치 화면 다크 도면과 같은 톤)
const FILL_DARK: Partial<Record<ElementType, string>> = {
  vehicleAisle: '#26282b',
  walkway: '#213049',
  crossing: '#45413a',
  shelf: '#22406a',
  dock: '#2c2e32',
  machine: '#2c2e32',
  forklift: '#f4a62a',
  truck: '#313337',
  worker: '#4cb868',
  wall: '#a5a8ae',
}

const STROKE_DARK: Partial<Record<ElementType, string>> = {
  shelf: '#5b8fd6',
  dock: '#4b4e55',
  machine: '#4b4e55',
}

/** 템플릿 카드용 축소 배치도 (읽기 전용 SVG) */
export function MiniLayout({ elements, widthM, heightM }: { elements: LayoutElement[]; widthM: number; heightM: number }) {
  const dark = useTheme().theme === 'dark'
  const fill = dark ? FILL_DARK : FILL
  const stroke = dark ? STROKE_DARK : STROKE
  const sorted = [...elements].sort((a, b) => CATALOG_BY_TYPE[a.type].layer - CATALOG_BY_TYPE[b.type].layer)
  return (
    <svg className="mini-layout" viewBox={`0 0 ${widthM} ${heightM}`} role="img" aria-label="배치 미리보기">
      <rect x={0} y={0} width={widthM} height={heightM} fill={dark ? '#1c1d20' : '#fff'} stroke={dark ? '#3c3e44' : '#dde5ef'} strokeWidth={0.2} />
      {sorted.map((e) => (
        <rect
          key={e.id}
          x={e.x}
          y={e.y}
          width={e.w}
          height={e.h}
          rx={e.type === 'worker' ? e.w / 2 : 0.2}
          fill={fill[e.type] ?? (dark ? '#2c2e32' : '#e6ecf3')}
          stroke={stroke[e.type] ?? 'none'}
          strokeWidth={0.25}
          transform={`rotate(${e.rotation} ${e.x + e.w / 2} ${e.y + e.h / 2})`}
        />
      ))}
    </svg>
  )
}
