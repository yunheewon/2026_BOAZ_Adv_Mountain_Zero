import { CATALOG_BY_TYPE as catalog } from '../src/data/catalog'
export * from '../src/data/catalog'

// In this build the route is determined by the engine. Expose the speed input for workers too.
export const ROUTE_OPTIONS = ['자동 지정']
export const CATALOG_BY_TYPE = { ...catalog, worker: { ...catalog.worker, vehicle: true } }
