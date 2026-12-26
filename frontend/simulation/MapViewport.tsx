import type { ComponentProps } from 'react'
import { SceneViewport } from '../src/components/SceneViewport'
import { useElementSize } from '../src/hooks/useElementSize'

const blank = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'/%3E"

// Fit the full floor to the panel. All pan and zoom controls remain in the team's viewport.
export function MapViewport({ className, ...props }: Omit<ComponentProps<typeof SceneViewport>, 'src'>) {
  const [ref, box] = useElementSize<HTMLDivElement>()
  const scale = Math.min(box.width / props.imageWidth, box.height / props.imageHeight)
  return (
    <div ref={ref} className={className} style={{ display: 'grid', placeItems: 'center', background: '#eef1f5', overflow: 'hidden' }}>
      {scale > 0 && <SceneViewport {...props} src={blank}
        style={{ width: props.imageWidth * scale, height: props.imageHeight * scale }} />}
    </div>
  )
}
