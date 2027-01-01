// Opt-in build. Reuse the team's entry and configuration without rewriting any source files.
import { fileURLToPath } from 'node:url'
import { build, normalizePath } from 'vite'

const here = name => normalizePath(fileURLToPath(new URL(name, import.meta.url)))
const bindings = new Map([
  [here('../src/pages/TemplatesPage.tsx'), {
    '../data/example': 'templates.ts',
  }],
  [here('../src/App.tsx'), {
    './pages/simulation/SimulationPage': 'Screens.tsx',
    './pages/analysis/ResultPage': 'Screens.tsx',
    './pages/analysis/OptimalPage': 'Screens.tsx',
  }],
  [here('../src/pages/layout/LayoutPage.tsx'), {
    '../../api/forksight': 'api.ts',
    '../../state/AppState': 'workspace.ts',
    './PropertiesPopover': 'AutoProperties.tsx',
    './geometry': 'motion.ts',
  }],
  [here('../src/pages/layout/PropertiesPopover.tsx'), {
    '../../data/catalog': 'catalog.ts',
  }],
])

const resolved = new Set()
await build({
  root: here('../'),
  build: { outDir: here('./dist') },
  plugins: [{
    name: 'forksight-simulation',
    enforce: 'pre',
    resolveId(source, importer) {
      if (!importer) return
      const slots = bindings.get(normalizePath(importer))
      if (slots && Object.hasOwn(slots, source)) {
        resolved.add(source)
        return here(slots[source])
      }
    },
    buildEnd(error) {
      if (error) return
      for (const slots of bindings.values()) {
        for (const source of Object.keys(slots)) {
          if (!resolved.has(source)) this.error('Check simulation binding for ' + source)
        }
      }
    },
  }],
})
