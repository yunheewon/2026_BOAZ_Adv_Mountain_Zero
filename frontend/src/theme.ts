import { useSyncExternalStore } from 'react'

/** 화면 테마 (라이트 · 다크) */
export type Theme = 'light' | 'dark'

const KEY = 'forksight.theme'
const listeners = new Set<() => void>()

const read = (): Theme => (localStorage.getItem(KEY) === 'dark' ? 'dark' : 'light')

let theme: Theme = typeof window !== 'undefined' ? read() : 'light'

function apply() {
  document.documentElement.dataset.theme = theme
  listeners.forEach((l) => l())
}

/** 앱 시작 시 한 번: 저장된 테마를 그리기 전에 적용(깜빡임 방지) */
export function initTheme() {
  apply()
  // 다른 탭에서 바꾸면 따라가기
  window.addEventListener('storage', (e) => {
    if (e.key === KEY) {
      theme = read()
      apply()
    }
  })
}

export function setTheme(next: Theme) {
  theme = next
  localStorage.setItem(KEY, next)
  apply()
}

const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

/** 현재 테마와 바꾸는 함수 */
export function useTheme() {
  const t = useSyncExternalStore(subscribe, () => theme)
  return { theme: t, setTheme }
}
