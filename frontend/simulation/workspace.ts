import { useCallback, useLayoutEffect } from 'react'
import { useAppState as useTeamState } from '../src/state/AppState'
import { useRoute } from '../src/router'
import { plans } from './api'

// Used only by the simulation build's layout page.
export function useAppState() {
  const state = useTeamState()
  const { updateWorkspace: update } = state
  const id = useRoute().segments[1]
  const plan = state.getWorkspace(id)?.plan
  useLayoutEffect(() => {
    if (!plan) return
    plans.set(id, plan)
    return () => { plans.delete(id) }
  }, [id, plan])

  const updateWorkspace = useCallback<typeof update>((key, patch) => {
    update(key, ws => {
      const change = typeof patch === 'function' ? patch(ws) : patch
      if ((change.elements || change.plan) && !change.result) {
        return { ...change, result: undefined, status: change.status === 'ready' ? 'ready' : 'editing' }
      }
      return change
    })
  }, [update])
  return { ...state, updateWorkspace }
}
