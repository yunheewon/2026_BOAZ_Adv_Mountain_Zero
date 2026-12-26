import type { ComponentProps } from 'react'
import { PropertiesPopover as Properties } from '../src/pages/layout/PropertiesPopover'
import { CATALOG_BY_TYPE, ROUTE_OPTIONS } from './catalog'

export function PropertiesPopover(props: ComponentProps<typeof Properties>) {
  const { el } = props
  if (!CATALOG_BY_TYPE[el.type].vehicle) return <Properties {...props} />
  const speed = el.maxSpeedKmh ?? (['agv', 'worker'].includes(el.type) ? 4 : 8)
  return <Properties {...props} el={{ ...el, route: ROUTE_OPTIONS[0], maxSpeedKmh: speed }} />
}
