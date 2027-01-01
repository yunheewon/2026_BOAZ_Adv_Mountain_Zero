import { TEMPLATES as originals } from '../src/data/example'
import { withMotionDefaults } from './motion'

// Apply the profile to fresh templates only, preserving edits in saved layouts.
export const TEMPLATES = originals.map(template => ({
  ...template,
  build: () => template.build().map(withMotionDefaults),
}))
