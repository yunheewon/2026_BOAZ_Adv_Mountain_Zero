import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'

/** 공용 재질 · 텍스처 · 도형 도우미. 같은 재질은 한 번만 만들어 재사용한다. */

const cache = new Map<string, THREE.MeshStandardMaterial>()
export function mat(color: number, o: THREE.MeshStandardMaterialParameters = {}) {
  const key = color + JSON.stringify(o)
  let m = cache.get(key)
  if (!m) {
    m = new THREE.MeshStandardMaterial({ color, roughness: 0.7, metalness: 0, ...o })
    cache.set(key, m)
  }
  return m
}

export const M = {
  steelBlue: () => mat(0x1d4f9c, { roughness: 0.45, metalness: 0.35 }),
  beamOrange: () => mat(0xe8641c, { roughness: 0.45, metalness: 0.3 }),
  galv: () => mat(0xb9c0c8, { roughness: 0.35, metalness: 0.8 }),
  darkSteel: () => mat(0x2a2f36, { roughness: 0.5, metalness: 0.6 }),
  rubber: () => mat(0x16181b, { roughness: 0.9 }),
  wood: () => mat(0xb88d5c, { roughness: 0.85 }),
  woodDark: () => mat(0x9a7247, { roughness: 0.85 }),
  carton: (i: number) => mat([0xc9a06a, 0xd4ae78, 0xbf9460][i % 3], { roughness: 0.9 }),
  wrap: () => mat(0xeef2f5, { roughness: 0.25, transparent: true, opacity: 0.35 }),
  yellow: () => mat(0xf3b51b, { roughness: 0.45, metalness: 0.15 }),
  black: () => mat(0x1b1d20, { roughness: 0.6 }),
  white: () => mat(0xf4f5f2, { roughness: 0.55 }),
  lineYellow: () => mat(0xf2c12e, { roughness: 0.55 }),
  red: () => mat(0xd23b2e, { roughness: 0.4 }),
}

/** 밝은 화면 / 어두운 화면에서 불투명도를 다르게 쓰는 바닥 표시 (밝은 화면은 진하게) */
export function themed<T extends THREE.Material>(m: T, light: number, dark: number) {
  m.userData.op = [light, dark]
  m.opacity = light
  return m
}

/** 결정적 난수 — 같은 배치는 매번 같은 적재 모양이 나오게 한다 */
export function rng(seed: number) {
  let s = (Math.abs(seed) % 2147483646) + 1
  return () => (s = (s * 16807) % 2147483647) / 2147483647
}
export function hash(text: string) {
  let h = 0
  for (const c of text) h = (h * 31 + c.charCodeAt(0)) | 0
  return h
}

export function canvasTexture(size: number, draw: (g: CanvasRenderingContext2D, s: number) => void, repeat?: [number, number]) {
  const c = document.createElement('canvas')
  c.width = c.height = size
  draw(c.getContext('2d')!, size)
  const t = new THREE.CanvasTexture(c)
  t.colorSpace = THREE.SRGBColorSpace
  t.anisotropy = 8
  if (repeat) {
    t.wrapS = t.wrapT = THREE.RepeatWrapping
    t.repeat.set(...repeat)
  }
  return t
}

let concreteTex: THREE.CanvasTexture | null = null
/** 콘크리트 바닥 (12 m 반복, 6 m 줄눈) */
export function concrete() {
  if (concreteTex) return concreteTex
  const r = rng(7)
  concreteTex = canvasTexture(1024, (g, s) => {
    g.fillStyle = '#c9ccd0'
    g.fillRect(0, 0, s, s)
    for (let i = 0; i < 26000; i++) {
      const v = (180 + r() * 40) | 0
      g.fillStyle = `rgba(${v},${v},${v + 3},${0.08 + r() * 0.1})`
      g.fillRect(r() * s, r() * s, 1 + r() * 2, 1 + r() * 2)
    }
    // 큰 얼룩 무늬는 넣지 않음: 넓은 바닥에서 반복되며 울퉁불퉁해 보임
    g.strokeStyle = 'rgba(120,124,130,.35)'
    g.lineWidth = 2
    g.beginPath()
    g.moveTo(s / 2, 0); g.lineTo(s / 2, s)
    g.moveTo(0, s / 2); g.lineTo(s, s / 2)
    g.stroke()
  })
  concreteTex.wrapS = concreteTex.wrapT = THREE.RepeatWrapping
  return concreteTex
}

let hatchTex: THREE.CanvasTexture | null = null
/** 노랑·검정 빗금 (출입 제한 · 설비 주변) — 2 m 반복 */
export function hatch() {
  if (hatchTex) return hatchTex
  hatchTex = canvasTexture(256, (g, s) => {
    g.fillStyle = '#f2c12e'
    g.fillRect(0, 0, s, s)
    g.strokeStyle = '#1b1d20'
    g.lineWidth = 34
    for (let k = -s; k < s * 2; k += 96) {
      g.beginPath(); g.moveTo(k, 0); g.lineTo(k + s, s); g.stroke()
    }
  })
  hatchTex.wrapS = hatchTex.wrapT = THREE.RepeatWrapping
  return hatchTex
}

/** 같은 재질의 상자 여러 개를 한 메시로 합친다 (그리기 호출 수를 줄여 성능 확보) */
export class Batch {
  private geos: THREE.BufferGeometry[] = []
  private material: THREE.Material
  private parent: THREE.Object3D
  constructor(material: THREE.Material, parent: THREE.Object3D) {
    this.material = material
    this.parent = parent
  }
  box(w: number, h: number, d: number, x: number, y: number, z: number, rot?: { x?: number; y?: number; z?: number }) {
    const g = new THREE.BoxGeometry(w, h, d)
    if (rot?.x) g.rotateX(rot.x)
    if (rot?.z) g.rotateZ(rot.z)
    if (rot?.y) g.rotateY(rot.y)
    g.translate(x, y, z)
    this.geos.push(g)
  }
  cyl(r: number, h: number, x: number, y: number, z: number, axis: 'x' | 'y' | 'z' = 'y', seg = 16) {
    const g = new THREE.CylinderGeometry(r, r, h, seg)
    if (axis === 'x') g.rotateZ(Math.PI / 2)
    if (axis === 'z') g.rotateX(Math.PI / 2)
    g.translate(x, y, z)
    this.geos.push(g)
  }
  done() {
    if (!this.geos.length) return null
    const m = new THREE.Mesh(mergeGeometries(this.geos), this.material)
    m.castShadow = m.receiveShadow = true
    this.parent.add(m)
    this.geos.forEach(g => g.dispose())
    this.geos = []
    return m
  }
}

export function box(w: number, h: number, d: number, material: THREE.Material, x: number, y: number, z: number, parent: THREE.Object3D, cast = true) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material)
  m.position.set(x, y, z)
  m.castShadow = cast
  m.receiveShadow = true
  parent.add(m)
  return m
}

export function cyl(r: number, h: number, material: THREE.Material, x: number, y: number, z: number, parent: THREE.Object3D, axis: 'x' | 'y' | 'z' = 'y', seg = 20) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, seg), material)
  m.position.set(x, y, z)
  if (axis === 'x') m.rotation.z = Math.PI / 2
  if (axis === 'z') m.rotation.x = Math.PI / 2
  m.castShadow = true
  m.receiveShadow = true
  parent.add(m)
  return m
}

/** 바닥에 칠한 면 (도장선 · 구역). 로컬 좌표 중심 기준 */
export function decal(w: number, d: number, material: THREE.Material, x: number, z: number, parent: THREE.Object3D, y = 0.004) {
  // 깜빡임(z-fighting) 방지:
  //  - 바닥과는 높이 차(×3) + polygonOffset 으로 항상 앞
  //  - 표시끼리는 깊이를 쓰지 않고(depthWrite off) 층(y)에 따른 그리기 순서로만 겹친다
  const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), decalMat(material))
  m.rotation.x = -Math.PI / 2
  m.position.set(x, y * 3, z)
  m.renderOrder = Math.round(y * 10000)
  m.receiveShadow = true
  parent.add(m)
  return m
}

const decalCache = new WeakMap<THREE.Material, THREE.Material>()
/** 바닥 표시용 재질 — 원래 재질(3D 물체에도 쓰임)은 그대로 두고 복사본을 만든다 */
function decalMat(src: THREE.Material) {
  let m = decalCache.get(src)
  if (!m) {
    m = src.clone()
    m.transparent = true
    m.depthWrite = false
    m.polygonOffset = true
    m.polygonOffsetFactor = -1
    m.polygonOffsetUnits = -4
    if (src === M.lineYellow()) m.userData.glow = 0x8a6a00
    if (src === M.white()) m.userData.glow = 0x666666
    decalCache.set(src, m)
  }
  return m
}

/** 표지판용 글자 텍스처 */
export function labelTexture(text: string, bg = '#1d4f9c', fg = '#ffffff') {
  const t = canvasTexture(256, (g, s) => {
    g.fillStyle = bg
    g.fillRect(0, 0, s, s / 2)
    g.fillStyle = fg
    g.font = `bold ${text.length > 4 ? 52 : 72}px SUIT, system-ui, sans-serif`
    g.textAlign = 'center'
    g.textBaseline = 'middle'
    g.fillText(text, s / 2, s / 4 + 4)
  })
  t.repeat.set(1, 0.5)
  t.offset.set(0, 0.5)
  return t
}

/** 장면을 지울 때 지오메트리 · 텍스처 메모리를 반납한다 (공용 재질은 남겨 둔다) */
export function disposeTree(root: THREE.Object3D) {
  root.traverse(o => {
    const mesh = o as THREE.Mesh
    if (mesh.geometry) mesh.geometry.dispose()
    const ms = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : []
    for (const m of ms) {
      if ([...cache.values()].includes(m as THREE.MeshStandardMaterial)) continue
      const std = m as THREE.MeshStandardMaterial
      if (std.map && std.map !== concreteTex && std.map !== hatchTex) std.map.dispose()
      m.dispose()
    }
  })
}
