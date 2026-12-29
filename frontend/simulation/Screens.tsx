import type { ComponentProps } from 'react'
import { SimulationPage as ExampleReplay } from '../src/pages/simulation/SimulationPage'
import { ResultPage as ExampleResults } from '../src/pages/analysis/ResultPage'
import { OptimalPage as ExampleOptimal } from '../src/pages/analysis/OptimalPage'
import { GlobalNav } from '../src/components/GlobalNav'
import { StageNav } from '../src/components/StageNav'
import { Button } from '../src/components/Button'
import { navigate, paths, useRoute } from '../src/router'
import { isLive } from './api'
import { LivePage } from './LivePage'
import { LiveResults } from './LiveResults'

export function SimulationPage(props: ComponentProps<typeof ExampleReplay>) {
  const eventId = useRoute().query.get('event')
  const { result, workspace } = props
  if (!isLive(result)) return <ExampleReplay {...props} />
  return <LivePage key={result.id} workspace={workspace} result={result} eventId={eventId} />
}

export function ResultPage(props: ComponentProps<typeof ExampleResults>) {
  const { result, workspace } = props
  if (!isLive(result)) return <ExampleResults {...props} />
  return <LiveResults workspace={workspace} result={result} />
}

export function OptimalPage(props: ComponentProps<typeof ExampleOptimal>) {
  const { workspace, result } = props
  if (!isLive(result)) return <ExampleOptimal {...props} />
  return (
    <div className="page">
      <GlobalNav />
      <StageNav workspace={workspace} stage="optimal" />
      <div className="fs-empty">
        자동 최적화는 준비 중입니다. 시뮬레이션에서 속도 변경을 시험할 수 있습니다.
        <Button onClick={() => navigate(paths.simulation(workspace.id))}>시뮬레이션으로 이동</Button>
      </div>
    </div>
  )
}
