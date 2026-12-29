/**
 * FORKSIGHT API 연결 지점
 *
 * 도면 업로드(uploadFloorPlan)는 백엔드에 연결되어 있습니다. 나머지 함수는 아직
 * src/data/example.ts 의 예시 데이터를 돌려줍니다. 각 함수의 `TODO(API)` 주석 위치에서
 * fetch 로 바꾸면 되고, 화면 컴포넌트는 이 파일의 함수 시그니처만 사용합니다.
 *
 */
import type { FloorPlan, LayoutElement, OptimalPlan, SimulationResult, TrialResult } from '../types'
import { exampleBaselineResult, exampleOptimalPlan } from '../data/example'

// 개발 서버(vite, 5173)에서는 FastAPI(8000)로, 빌드해서 FastAPI 가 함께 내보낼 때는 같은 주소로 요청한다
export const API_BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL ?? (import.meta.env.DEV ? 'http://localhost:8000' : '')

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** API 미연결 상태에서 보낼 요청을 개발 콘솔에 남긴다 (연결 후 fetch 로 교체) */
function pendingRequest(endpoint: string, payload: unknown) {
  if (import.meta.env.DEV) console.debug(`[API 미연결 · 예시 데이터 사용] ${endpoint}`, payload)
}

/** 도면 업로드 → 크기·요소 인식 (백엔드 app/floorplan 파이프라인) */
export async function uploadFloorPlan(file: File): Promise<{ plan: FloorPlan; elements: LayoutElement[] }> {
  // 축척(width_m 등)을 보내지 않으면 서버가 벽 두께로 크기를 어림한다 → "도면 확인" 화면에서 가로·세로를 고친다
  const body = new FormData()
  body.append('file', file)
  body.append('with_overlay', 'false')
  body.append('with_preview', 'true')
  const response = await fetch(`${API_BASE_URL}/api/v1/floorplans`, { method: 'POST', body }).catch(() => {
    throw new Error('도면 인식 서버에 연결할 수 없습니다. FastAPI 실행 상태를 확인하세요.')
  })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : '도면을 인식하지 못했습니다. 다른 파일로 시도하세요.')
  }
  const data: { plan: FloorPlan; elements: LayoutElement[]; preview_png_base64?: string | null } =
    await response.json()
  const { fileName, widthM, heightM, gridM, rotation } = data.plan
  // 미리보기는 서버가 건물 범위만 잘라 준 그림을 쓴다. 원본에는 여백·치수선·표제란이 있어 요소 위치와 어긋난다
  let previewUrl: string | undefined
  if (data.preview_png_base64) {
    const bytes = Uint8Array.from(atob(data.preview_png_base64), (c) => c.charCodeAt(0))
    previewUrl = URL.createObjectURL(new Blob([bytes], { type: 'image/png' }))
  }
  return { plan: { fileName, previewUrl, widthM, heightM, gridM, rotation }, elements: data.elements }
}

/** 기준안 시뮬레이션 실행 */
export async function runBaselineSimulation(
  workspaceId: string,
  elements: LayoutElement[],
  durationMin: number,
): Promise<SimulationResult> {
  // TODO(API): POST `${API_BASE_URL}/api/v1/simulations`
  //            body { workspaceId, elements, durationMin } → SimulationResult
  pendingRequest('POST /api/v1/simulations', { workspaceId, elements, durationMin })
  await wait(1200)
  return exampleBaselineResult(durationMin * 60)
}

/** 권장 조치 시험 실행 (기준안은 바뀌지 않음) */
export async function runTrial(
  result: SimulationResult,
  actionId: string,
  paramValue: number,
): Promise<TrialResult> {
  // TODO(API): POST `${API_BASE_URL}/api/v1/simulations/${result.id}/trials`
  //            body { actionId, paramValue } → TrialResult
  pendingRequest(`POST /api/v1/simulations/${result.id}/trials`, { actionId, paramValue })
  await wait(1000)
  const action = result.actions.find((a) => a.id === actionId)
  if (!action) throw new Error(`알 수 없는 권장 조치: ${actionId}`)
  return action.example
}

/** 모델 최적화 결과 (개별 시험안과 독립) */
export async function fetchOptimalPlan(result: SimulationResult): Promise<OptimalPlan> {
  // TODO(API): GET `${API_BASE_URL}/api/v1/simulations/${result.id}/optimal` → OptimalPlan
  pendingRequest(`GET /api/v1/simulations/${result.id}/optimal`, null)
  await wait(200)
  return exampleOptimalPlan(result.durationSec)
}

/** 로그인 */
export async function login(userId: string, password: string): Promise<{ name: string }> {
  // TODO(API): POST `${API_BASE_URL}/api/v1/auth/login` → { name, token }
  //            저장된 작업장 목록은 GET /api/v1/workspaces 로 받아 AppState 에 넣는다.
  pendingRequest('POST /api/v1/auth/login', { userId, hasPassword: password.length > 0 })
  await wait(400)
  return { name: userId.trim() || '운영자' }
}
