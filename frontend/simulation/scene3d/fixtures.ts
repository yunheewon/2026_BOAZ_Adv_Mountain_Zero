import * as THREE from 'three'
import type { LayoutElement } from '../../src/types'
import { Batch, M, box, canvasTexture, cyl, decal, hash, hatch, labelTexture, mat, rng, themed } from './materials'

/**
 * 배치도의 고정 요소를 실제 구조물 형태의 3D 객체로 만든다.
 * 좌표: 배치도 x → 3D x, 배치도 y → 3D z, 높이는 y. 단위 m.
 * 요소마다 중심에 그룹을 두고 배치도 회전(시계 방향, 도)을 y축 회전으로 옮긴다.
 * 그룹 안에서는 길이(w)가 x축, 폭(h)이 z축이다.
 */

export const WALL_H = 2.6 // 잘라 낸 단면처럼 낮게 보여 안쪽이 가리지 않게 한다

export function buildFixture(el: LayoutElement): THREE.Object3D | null {
  const g = new THREE.Group()
  g.name = el.id
  g.position.set(el.x + el.w / 2, 0, el.y + el.h / 2)
  g.rotation.y = -THREE.MathUtils.degToRad(el.rotation)
  const L = el.w, D = el.h
  const r = rng(hash(el.id + el.label))
  switch (el.type) {
    case 'wall': wall(g, L, D); break
    case 'column': column(g, L, D); break
    case 'door': door(g, L, D, el.doorUse === 'vehicle'); break
    case 'dock': dock(g, L, D); break
    case 'machine': machine(g, L, D); break
    case 'workbench': workbench(g, L, D); break
    case 'conveyor': conveyor(g, L, D); break
    case 'shelf': rack(g, L, D, el.label, r); break
    case 'pallet': palletStack(g, L, D, r); break
    case 'waiting': zone(g, L, D, el.label, el.zoneUse ?? 'inbound'); break
    case 'charger': charger(g, L, D); break
    case 'vehicleAisle': aisle(g, L, D); break
    case 'walkway': walkway(g, L, D); break
    case 'crossing': crossing(g, L, D); break
    case 'speedLimit': speedSign(g, L, D, el.limitKmh ?? 10); break
    case 'fence': fence(g, L, D); break
    case 'speedBump': speedBump(g, L, D); break
    case 'oneWay': oneWay(g, L, D); break
    case 'stopLine': stopLine(g, L, D); break
    case 'restricted': restricted(g, L, D, el.label); break
    case 'mirror': mirror(g, L, D); break
    default: return null
  }
  return g
}

// ---------- 건물 ----------
let panelTex: THREE.CanvasTexture | null = null
function wall(g: THREE.Group, L: number, D: number) {
  panelTex ??= canvasTexture(256, (c, s) => {
    c.fillStyle = '#d9dee4'; c.fillRect(0, 0, s, s)
    for (let i = 0; i < 8; i++) { c.fillStyle = i % 2 ? '#cfd5dc' : '#e2e6eb'; c.fillRect(i * s / 8, 0, s / 16, s) }
    c.fillStyle = 'rgba(40,60,90,.2)'; c.fillRect(0, s * 0.82, s, s * 0.18)
  })
  const t = panelTex.clone()
  t.wrapS = t.wrapT = THREE.RepeatWrapping
  t.repeat.set(Math.max(1, L / 2.5), 1)
  t.needsUpdate = true
  const side = new THREE.MeshStandardMaterial({ map: t, roughness: 0.5, metalness: 0.3 })
  side.userData.themeWall = true
  const cap = mat(0x47515d, { roughness: 0.6 })
  const w = new THREE.Mesh(new THREE.BoxGeometry(L, WALL_H, D), [side, side, cap, cap, side, side])
  w.position.y = WALL_H / 2
  w.castShadow = w.receiveShadow = true
  g.add(w)
}

function column(g: THREE.Group, L: number, D: number) {
  const H = 7, s = Math.min(L, D)
  const b = new Batch(mat(0x5f6b7a, { roughness: 0.45, metalness: 0.5 }), g)
  b.box(s, H, s * 0.08, 0, H / 2, -s * 0.46)
  b.box(s, H, s * 0.08, 0, H / 2, s * 0.46)
  b.box(s * 0.1, H, s * 0.9, 0, H / 2, 0)
  b.done()
  // 기둥 보호대 (노랑·검정)
  box(s + 0.3, 1.0, s + 0.3, M.yellow(), 0, 0.5, 0, g)
  for (let k = 0; k < 3; k++) box(s + 0.31, 0.12, s + 0.31, M.black(), 0, 0.2 + k * 0.3, 0, g)
}

function door(g: THREE.Group, L: number, D: number, vehicle: boolean) {
  const H = vehicle ? WALL_H : 2.2
  const frame = mat(vehicle ? 0x5f6b7a : 0x3d4652, { roughness: 0.45, metalness: 0.5 })
  const b = new Batch(frame, g)
  b.box(0.12, H, D, -L / 2 + 0.06, H / 2, 0)
  b.box(0.12, H, D, L / 2 - 0.06, H / 2, 0)
  b.box(L, 0.16, D, 0, H - 0.08, 0)
  b.done()
  if (vehicle) {
    // 말아 올린 셔터 + 노랑·검정 문틀 표시
    cyl(0.22, L - 0.2, mat(0x9aa3ad, { metalness: 0.6, roughness: 0.35 }), 0, H - 0.3, 0, g, 'x')
    for (const sx of [-1, 1]) for (let k = 0; k < 4; k++)
      box(0.13, 0.3, D + 0.02, k % 2 ? M.black() : M.yellow(), sx * (L / 2 - 0.06), 0.15 + k * 0.6, 0, g)
  } else {
    // 열린 문짝
    const leaf = box(0.05, 2.05, Math.min(1, L * 0.45), mat(0x7fa6d8, { roughness: 0.35, metalness: 0.2 }), -L / 2 + 0.2, 1.05, D / 2 + 0.45, g)
    leaf.rotation.y = Math.PI / 2.6
    box(0.6, 0.25, 0.02, mat(0x2fb37a, { emissive: 0x2fb37a, emissiveIntensity: 0.7 }), 0, H + 0.25, 0, g) // 비상구 표시
  }
  decal(L, 1.2, themed(mat(vehicle ? 0xf2c12e : 0x3fa66a, { roughness: 0.6, transparent: true }), 0.85, 0.6), 0, D / 2 + 0.6, g, 0.006)
}

function dock(g: THREE.Group, L: number, D: number) {
  decal(L, D, themed(mat(0x8f98a3, { roughness: 0.8, transparent: true }), 0.55, 0.5), 0, 0, g, 0.003)
  for (const [x, z, w, d] of [[0, -D / 2 + 0.06, L, 0.12], [0, D / 2 - 0.06, L, 0.12], [-L / 2 + 0.06, 0, 0.12, D], [L / 2 - 0.06, 0, 0.12, D]] as const)
    decal(w, d, M.lineYellow(), x, z, g, 0.005)
  // 도크 레벨러(철판) + 범퍼 + 바퀴 멈춤대
  const lev = Math.min(2.4, L * 0.6)
  box(lev, 0.08, 2.2, mat(0x6f7884, { roughness: 0.4, metalness: 0.7 }), 0, 0.04, -D / 2 + 1.1, g)
  box(lev, 0.03, 0.15, M.yellow(), 0, 0.09, -D / 2 + 2.15, g)
  for (const sx of [-1, 1]) box(0.25, 0.45, 0.2, M.black(), sx * (lev / 2 + 0.2), 0.45, -D / 2 + 0.1, g)
  for (const sx of [-1, 1]) box(0.3, 0.25, 0.5, M.yellow(), sx * 0.9, 0.13, -D / 2 + 3.4, g)
  // 도크 신호등
  box(0.18, 0.4, 0.12, M.darkSteel(), L / 2 - 0.3, 1.8, -D / 2 + 0.1, g)
  cyl(0.05, 0.03, mat(0xe5484d, { emissive: 0xe5484d, emissiveIntensity: 0.9 }), L / 2 - 0.3, 1.9, -D / 2 + 0.17, g, 'z')
  cyl(0.05, 0.03, mat(0x2fb37a, { emissive: 0x2fb37a, emissiveIntensity: 0.2 }), L / 2 - 0.3, 1.72, -D / 2 + 0.17, g, 'z')
}

// ---------- 생산 · 작업 ----------
function machine(g: THREE.Group, L: number, D: number) {
  const body = mat(0xdfe3e8, { roughness: 0.4, metalness: 0.3 }), accent = mat(0x2f6fd0, { roughness: 0.4, metalness: 0.3 })
  const hz = themed(new THREE.MeshStandardMaterial({ map: hatchTex(L, D), roughness: 0.6, transparent: true }), 0.85, 0.55)
  decal(L, D, hz, 0, 0, g, 0.006)
  const bw = L * 0.62, bd = D * 0.5
  box(L * 0.7, 0.25, D * 0.6, M.darkSteel(), -L * 0.05, 0.13, 0, g)
  box(bw, 1.9, bd, body, -L * 0.05, 1.2, 0, g)
  box(bw, 0.14, bd + 0.02, accent, -L * 0.05, 2.2, 0, g)
  box(L * 0.25, 1.2, D * 0.42, body, -L * 0.1, 2.85, 0, g)
  box(Math.min(1.6, L * 0.18), 0.45, 0.05, mat(0x0f1a2a, { roughness: 0.2, metalness: 0.5, emissive: 0x0a2a55, emissiveIntensity: 0.6 }), -L * 0.05, 1.45, bd / 2 + 0.03, g)
  const vents = new Batch(mat(0x9aa3ad, { metalness: 0.6, roughness: 0.4 }), g)
  for (let i = 0; i < Math.min(6, Math.floor(bw / 0.6)); i++) vents.box(0.05, 0.9, bd + 0.03, -L * 0.3 + i * 0.5, 1.0, 0)
  vents.done()
  // 투입 컨베이어
  const cv = new Batch(M.galv(), g), cl = L * 0.25, cx = L * 0.3
  cv.box(cl, 0.08, Math.min(1, D * 0.3), cx, 0.85, 0)
  for (const s of [-0.5, 0.5]) cv.box(cl, 0.2, 0.05, cx, 0.9, s * Math.min(1, D * 0.3))
  for (const lx of [cx - cl * 0.4, cx + cl * 0.4]) for (const s of [-0.45, 0.45]) cv.box(0.06, 0.8, 0.06, lx, 0.4, s * Math.min(1, D * 0.3))
  cv.done()
  const rollers = new Batch(mat(0x8e969f, { metalness: 0.7, roughness: 0.3 }), g)
  for (let i = 0; i < Math.floor(cl / 0.25); i++) rollers.cyl(0.045, Math.min(1, D * 0.3), cx - cl / 2 + 0.15 + i * 0.25, 0.92, 0, 'z', 12)
  rollers.done()
  // 제어반 + 경광등
  box(0.7, 1.8, 0.45, mat(0xc9ced6, { roughness: 0.4, metalness: 0.3 }), -L * 0.42, 0.9, -D * 0.1, g)
  box(0.5, 0.3, 0.03, mat(0x172033, { emissive: 0x1f5ed8, emissiveIntensity: 0.25 }), -L * 0.42, 1.35, -D * 0.1 + 0.24, g)
  cyl(0.04, 0.6, M.galv(), L * 0.25, 2.5, -D * 0.2, g)
  ;[0x2fb37a, 0xf3b51b, 0xe5484d].forEach((c, k) =>
    cyl(0.08, 0.14, mat(c, { emissive: c, emissiveIntensity: k === 0 ? 0.9 : 0.15, roughness: 0.3 }), L * 0.25, 2.85 + k * 0.15, -D * 0.2, g))
  // 안전 펜스 (작업자 접근 쪽 한 면은 열어 둔다)
  const fx = L / 2 - 0.1, fz = D / 2 - 0.1
  fenceRun(g, -fx, -fz, fx, -fz)
  fenceRun(g, -fx, -fz, -fx, fz)
  fenceRun(g, fx, -fz, fx, fz * 0.2)
}

const hatchCache = new Map<string, THREE.Texture>()
function hatchTex(L: number, D: number) {
  const key = `${L.toFixed(1)}x${D.toFixed(1)}`
  let t = hatchCache.get(key)
  if (!t) {
    t = hatch().clone()
    t.wrapS = t.wrapT = THREE.RepeatWrapping
    t.repeat.set(L / 2, D / 2)
    t.needsUpdate = true
    hatchCache.set(key, t)
  }
  return t
}

function fenceRun(g: THREE.Object3D, x0: number, z0: number, x1: number, z1: number, H = 1.6) {
  const len = Math.hypot(x1 - x0, z1 - z0)
  if (len < 0.2) return
  const n = Math.max(1, Math.round(len / 1.5)), ang = Math.atan2(z1 - z0, x1 - x0)
  const posts = new Batch(M.yellow(), g)
  for (let i = 0; i <= n; i++) {
    posts.box(0.06, H, 0.06, x0 + (x1 - x0) * i / n, H / 2, z0 + (z1 - z0) * i / n)
    posts.box(0.18, 0.02, 0.18, x0 + (x1 - x0) * i / n, 0.01, z0 + (z1 - z0) * i / n)
  }
  posts.done()
  const meshMat = mat(0x3a3f46, { roughness: 0.6, metalness: 0.4, transparent: true, opacity: 0.35 })
  const p = new THREE.Mesh(new THREE.BoxGeometry(len, H - 0.25, 0.02), meshMat)
  p.position.set((x0 + x1) / 2, H / 2 + 0.05, (z0 + z1) / 2)
  p.rotation.y = -ang
  g.add(p)
  const top = new THREE.Mesh(new THREE.BoxGeometry(len, 0.04, 0.04), M.yellow())
  top.position.set((x0 + x1) / 2, H - 0.05, (z0 + z1) / 2)
  top.rotation.y = -ang
  top.castShadow = true
  g.add(top)
}

function workbench(g: THREE.Group, L: number, D: number) {
  const H = 0.9
  box(L, 0.05, D, mat(0x8a6a48, { roughness: 0.7 }), 0, H, 0, g)
  const legs = new Batch(mat(0x3f6fb5, { roughness: 0.45, metalness: 0.4 }), g)
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) legs.box(0.06, H, 0.06, sx * (L / 2 - 0.08), H / 2, sz * (D / 2 - 0.08))
  legs.box(L - 0.16, 0.04, 0.04, 0, 0.2, D / 2 - 0.08)
  legs.box(L - 0.16, 0.04, 0.04, 0, 0.2, -D / 2 + 0.08)
  legs.box(L - 0.1, 0.02, D - 0.1, 0, 0.22, 0)
  // 공구판 + 조명
  legs.box(0.05, 1.0, 0.05, -L / 2 + 0.1, H + 0.5, -D / 2 + 0.05)
  legs.box(0.05, 1.0, 0.05, L / 2 - 0.1, H + 0.5, -D / 2 + 0.05)
  legs.done()
  box(L - 0.2, 0.7, 0.03, mat(0x9aa3ad, { roughness: 0.5, metalness: 0.4 }), 0, H + 0.55, -D / 2 + 0.05, g)
  box(L - 0.3, 0.05, 0.12, mat(0xf4f6f8, { emissive: 0xfff8e8, emissiveIntensity: 0.5 }), 0, H + 1.0, -D / 2 + 0.15, g)
  const r = rng(Math.round(L * 100 + D))
  for (let i = 0; i < 3; i++) box(0.3 + r() * 0.2, 0.12 + r() * 0.15, 0.25, M.carton(i), -L / 3 + i * L / 3, H + 0.1, 0.1, g)
  box(0.4, 0.28, 0.05, mat(0x172033, { emissive: 0x1f5ed8, emissiveIntensity: 0.3 }), L / 2 - 0.4, H + 0.3, -D / 2 + 0.3, g)
}

function conveyor(g: THREE.Group, L: number, D: number) {
  const H = 0.8, wd = Math.min(D, 1.2)
  const frame = new Batch(M.galv(), g)
  for (const s of [-1, 1]) frame.box(L, 0.18, 0.05, 0, H, s * (wd / 2))
  const legs = Math.max(2, Math.round(L / 2) + 1)
  for (let i = 0; i < legs; i++) for (const s of [-1, 1]) frame.box(0.06, H, 0.06, -L / 2 + 0.1 + i * (L - 0.2) / (legs - 1), H / 2, s * (wd / 2 - 0.05))
  frame.done()
  const rollers = new Batch(mat(0x8e969f, { metalness: 0.7, roughness: 0.3 }), g)
  for (let i = 0; i < Math.floor(L / 0.2); i++) rollers.cyl(0.04, wd - 0.06, -L / 2 + 0.1 + i * 0.2, H + 0.02, 0, 'z', 10)
  rollers.done()
  const r = rng(Math.round(L * 10))
  for (let x = -L / 2 + 0.6; x < L / 2 - 0.4; x += 1.4 + r() * 1.2) box(0.45, 0.3, 0.4, M.carton(Math.floor(r() * 3)), x, H + 0.22, 0, g)
  box(0.1, 0.1, 0.1, mat(0xe5484d, { emissive: 0xe5484d, emissiveIntensity: 0.6 }), -L / 2 + 0.1, H + 0.4, wd / 2, g)
}

// ---------- 보관 ----------
function pallet(parent: THREE.Object3D, x: number, y: number, z: number, ry = 0) {
  const g = new THREE.Group()
  g.position.set(x, y, z)
  g.rotation.y = ry
  parent.add(g)
  const top = new Batch(M.wood(), g), blocks = new Batch(M.woodDark(), g)
  for (const s of [-0.5, 0, 0.5]) blocks.box(0.1, 0.1, 1.2, s, 0.08, 0)
  for (let i = 0; i < 7; i++) top.box(1.02, 0.022, 0.1, 0, 0.145, -0.54 + i * 0.18)
  for (const s of [-0.54, 0, 0.54]) top.box(1.1, 0.022, 0.1, 0, 0.011, s)
  top.done(); blocks.done()
  return g
}
export { pallet as buildPallet }

function load(parent: THREE.Object3D, x: number, y: number, z: number, kind: number, r: () => number) {
  const g = new THREE.Group()
  g.position.set(x, y, z)
  parent.add(g)
  if (kind === 0) {
    const a = new Batch(M.carton(0), g), b = new Batch(M.carton(1), g)
    const layers = 3 + Math.floor(r() * 2)
    for (let l = 0; l < layers; l++) for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++)
      ((i + j + l) % 2 ? a : b).box(0.34, 0.24, 0.34, -0.36 + i * 0.36, 0.13 + l * 0.25, -0.36 + j * 0.36)
    a.done(); b.done()
    const wr = new THREE.Mesh(new THREE.BoxGeometry(1.12, layers * 0.25 + 0.02, 1.12), M.wrap())
    wr.position.y = layers * 0.25 / 2 + 0.01
    g.add(wr)
  } else if (kind === 1) {
    const hh = 0.55 + r() * 0.35
    box(1.05, hh, 1.05, M.carton(2), 0, hh / 2 + 0.01, 0, g)
    box(1.06, 0.05, 0.2, mat(0xe7e1d4), 0, hh * 0.55, 0, g)
  } else {
    const dm = mat(r() < 0.5 ? 0x2b64b8 : 0x3a8a5a, { roughness: 0.35, metalness: 0.4 })
    const drums = new Batch(dm, g), rims = new Batch(M.galv(), g)
    for (const [a, b] of [[-0.27, -0.27], [0.27, -0.27], [-0.27, 0.27], [0.27, 0.27]]) {
      drums.cyl(0.25, 0.85, a, 0.44, b)
      rims.cyl(0.255, 0.03, a, 0.3, b); rims.cyl(0.255, 0.03, a, 0.6, b)
    }
    drums.done(); rims.done()
  }
}

function rack(g: THREE.Group, L: number, D: number, label: string, r: () => number) {
  const bays = Math.max(1, Math.round(L / 2.7)), bw = L / bays
  const levels = [0, 1.55, 3.1], top = 4.6
  const up = new Batch(M.steelBlue(), g), bm = new Batch(M.beamOrange(), g), dk = new Batch(M.galv(), g), bp = new Batch(M.darkSteel(), g)
  // 깊이가 넓으면 등을 맞댄 2열 랙
  const rows = D > 2.2 ? [-D / 4, D / 4] : [0]
  const rd = D > 2.2 ? D / 2 - 0.15 : D
  const perRow = Math.max(1, Math.floor((bw - 0.2) / 1.25))
  for (const rz of rows) {
    for (let i = 0; i <= bays; i++) {
      const fx = -L / 2 + i * bw
      for (const s of [-1, 1]) {
        up.box(0.09, top, 0.07, fx, top / 2, rz + s * (rd / 2 - 0.04))
        bp.box(0.16, 0.015, 0.14, fx, 0.008, rz + s * (rd / 2 - 0.04))
      }
      const span = rd - 0.08, n = 5
      for (let k = 0; k < n; k++) {
        const y0 = 0.25 + k * (top - 0.4) / n, y1 = 0.25 + (k + 1) * (top - 0.4) / n
        up.box(0.03, 0.03, span, fx, y0, rz)
        const len = Math.hypot(span, y1 - y0), ang = Math.atan2(y1 - y0, span) * (k % 2 ? 1 : -1)
        up.box(0.025, 0.025, len, fx, (y0 + y1) / 2, rz, { x: ang })
      }
    }
    for (let i = 0; i < bays; i++) {
      const cx = -L / 2 + bw * (i + 0.5)
      for (const ly of [...levels.slice(1), top - 0.05]) for (const s of [-1, 1]) bm.box(bw - 0.1, 0.12, 0.05, cx, ly, rz + s * (rd / 2 - 0.04))
      for (const ly of levels.slice(1)) for (let k = 0; k < 5; k++) dk.box(bw - 0.14, 0.012, 0.02, cx, ly + 0.065, rz - rd / 2 + 0.1 + k * (rd - 0.2) / 4)
      for (const ly of levels) for (let p = 0; p < perRow; p++) {
        if (r() < 0.18) continue
        const px = cx - (perRow - 1) * 0.65 + p * 1.3
        const baseY = ly === 0 ? 0 : ly + 0.07
        pallet(g, px, baseY, rz, Math.PI / 2)
        load(g, px, baseY + 0.16, rz, r() < 0.6 ? 0 : r() < 0.7 ? 1 : 2, r)
      }
    }
    for (const ex of [-L / 2 - 0.25, L / 2 + 0.25]) {
      box(0.12, 0.55, rd, M.yellow(), ex, 0.28, rz, g)
      for (let k = 0; k < 3; k++) box(0.125, 0.1, rd + 0.005, M.black(), ex, 0.12 + k * 0.17, rz, g)
    }
  }
  if (rows.length > 1) for (let i = 0; i <= bays; i++) up.box(0.04, 0.04, D / 2 - 0.2, -L / 2 + i * bw, top - 0.3, 0)
  up.done(); bm.done(); dk.done(); bp.done()
  const sign = new THREE.MeshStandardMaterial({ map: labelTexture(label.replace(/^선반\s*/, '')), roughness: 0.5 })
  for (const ex of [-L / 2 - 0.05, L / 2 + 0.05]) {
    const p = new THREE.Mesh(new THREE.PlaneGeometry(0.9, 0.45), sign)
    p.position.set(ex, top + 0.35, 0)
    p.rotation.y = ex < 0 ? -Math.PI / 2 : Math.PI / 2
    g.add(p)
  }
}

function palletStack(g: THREE.Group, L: number, D: number, r: () => number) {
  decal(L, D, themed(mat(0x8f98a3, { roughness: 0.8, transparent: true }), 0.4, 0.35), 0, 0, g, 0.003)
  const nx = Math.max(1, Math.floor(L / 1.3)), nz = Math.max(1, Math.floor(D / 1.3))
  for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) {
    const x = -L / 2 + L / nx * (i + 0.5), z = -D / 2 + D / nz * (j + 0.5)
    if (r() < 0.15) { pallet(g, x, 0, z); pallet(g, x, 0.16, z); pallet(g, x, 0.32, z); continue }
    pallet(g, x, 0, z)
    load(g, x, 0.16, z, r() < 0.7 ? 0 : 1, r)
  }
}

function zone(g: THREE.Group, L: number, D: number, label: string, use: string) {
  const color = use === 'outbound' ? 0x2f9e5b : use === 'forkliftWait' ? 0xe0a000 : 0x2f6fd0
  decal(L, D, themed(mat(color, { roughness: 0.7, transparent: true }), 0.24, 0.12), 0, 0, g, 0.004)
  const line = mat(color, { roughness: 0.6 })
  // 점선 테두리
  for (const [len, horiz, off] of [[L, true, -D / 2], [L, true, D / 2], [D, false, -L / 2], [D, false, L / 2]] as const) {
    for (let s = -len / 2; s < len / 2 - 0.2; s += 1) {
      const seg = Math.min(0.6, len / 2 - s)
      if (horiz) decal(seg, 0.16, line, s + seg / 2, off, g, 0.006)
      else decal(0.16, seg, line, off, s + seg / 2, g, 0.006)
    }
  }
  // 구역 이름: 바닥 글씨는 지게차 · 충전기 · 적재물에 가려지고 비스듬히 보여 읽기 어려워서, 화면을 향하는 작은 표지(크기 고정)로
  // 구역 앞쪽 테두리 바로 위 낮은 높이에 둬서 이동 주체 이름표(위쪽)와 겹치지 않게 함
  zoneSign(g, label, color, D / 2)
}

/** 구역 위 공중 표지판. 확대 · 회전과 상관없이 같은 크기로 읽힘 */
function zoneSign(g: THREE.Object3D, text: string, color: number, z: number) {
  const hex = '#' + color.toString(16).padStart(6, '0')
  const c = document.createElement('canvas')
  const ctx = c.getContext('2d')!
  const font = '700 40px SUIT, system-ui, sans-serif'
  ctx.font = font
  const tw = Math.ceil(ctx.measureText(text).width * 1.12) + 4 // 웹폰트 로딩 전후 폭 차이 여유
  const H = 64, pad = 22, dot = 14
  c.width = tw + pad * 2 + dot + 12; c.height = H
  ctx.font = font
  ctx.fillStyle = 'rgba(20, 27, 38, 0.78)'
  ctx.beginPath(); ctx.roundRect(1, 1, c.width - 2, H - 2, 14); ctx.fill()
  ctx.strokeStyle = hex; ctx.lineWidth = 3; ctx.stroke()
  ctx.fillStyle = hex
  ctx.beginPath(); ctx.arc(pad + dot / 2, H / 2, dot / 2, 0, Math.PI * 2); ctx.fill()
  ctx.fillStyle = '#f4f6f9'
  ctx.textBaseline = 'middle'
  ctx.fillText(text, pad + dot + 12, H / 2 + 2, tw) // 폭이 모자라면 잘리지 않고 살짝 좁아짐
  const t = new THREE.CanvasTexture(c)
  t.colorSpace = THREE.SRGBColorSpace
  t.anisotropy = 4
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, transparent: true, sizeAttenuation: false, depthWrite: false, depthTest: false, toneMapped: false })) // 설비에 가려지지 않게
  const h = 0.02 // 화면 높이 대비 크기 (이동 주체 이름표보다 작게)
  s.scale.set(h * c.width / H, h, 1)
  s.center.set(0.5, 0) // 아래 끝을 테두리에 맞춤
  s.position.set(0, 0.15, z)
  s.renderOrder = 700
  g.add(s)
}

/** 바닥에 칠한 글씨. 글자 길이에 맞춰 크기를 정하고(잘림 방지), 어두운 외곽선으로 밝은·어두운 바닥 모두에서 읽히게 한다 */
function floorText(g: THREE.Object3D, text: string, color: number, width: number, x: number, z: number) {
  const hex = '#' + color.toString(16).padStart(6, '0')
  const c = document.createElement('canvas')
  c.width = 1024; c.height = 256
  const ctx = c.getContext('2d')!
  const font = (px: number) => `800 ${px}px SUIT, system-ui, sans-serif`
  ctx.font = font(100)
  const px = Math.min(150, Math.floor(100 * 960 / Math.max(1, ctx.measureText(text).width)))
  ctx.font = font(px)
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.lineJoin = 'round'
  ctx.lineWidth = Math.max(6, px * 0.14)
  ctx.strokeStyle = 'rgba(20, 26, 36, 0.55)'
  ctx.strokeText(text, 512, 132)
  ctx.fillStyle = hex
  ctx.fillText(text, 512, 132)
  const t = new THREE.CanvasTexture(c)
  t.colorSpace = THREE.SRGBColorSpace
  t.anisotropy = 8
  const m = decal(width, width / 4, new THREE.MeshStandardMaterial({ map: t, transparent: true, roughness: 0.6, emissive: color, emissiveMap: t, emissiveIntensity: 0.25 }), x, z, g, 0.008)
  m.castShadow = false
}

function charger(g: THREE.Group, L: number, D: number) {
  decal(L, D, themed(mat(0x2fb37a, { roughness: 0.7, transparent: true }), 0.45, 0.25), 0, 0, g, 0.0045) // 대기 구역 위에 놓일 때 그 위로
  box(0.6, 1.5, 0.4, mat(0xe9edf1, { roughness: 0.35, metalness: 0.3 }), 0, 0.75, -D / 2 + 0.25, g)
  box(0.64, 0.1, 0.44, mat(0x2fb37a, { roughness: 0.4 }), 0, 1.47, -D / 2 + 0.25, g) // 본체 윗면(1.5 m)과 같은 높이면 깜빡이므로 살짝 크고 높게
  box(0.32, 0.22, 0.02, mat(0x0f1a2a, { emissive: 0x2fb37a, emissiveIntensity: 0.5 }), 0, 1.15, -D / 2 + 0.46, g)
  const cable = new THREE.Mesh(new THREE.TorusGeometry(0.18, 0.025, 8, 20, Math.PI * 1.5), M.rubber())
  cable.position.set(0.32, 0.8, -D / 2 + 0.3)
  cable.rotation.y = Math.PI / 2
  g.add(cable)
  box(Math.min(1.2, L * 0.6), 0.02, 0.15, M.lineYellow(), 0, 0.01, D / 2 - 0.3, g)
}

// ---------- 바닥 표시 · 안전 시설 ----------
function aisle(g: THREE.Group, L: number, D: number) {
  decal(L, D, themed(mat(0x9aa3ad, { roughness: 0.8, transparent: true, depthWrite: false }), 0.5, 0.35), 0, 0, g, 0.003)
  const y = M.lineYellow()
  decal(L, 0.16, y, 0, -D / 2 + 0.08, g, 0.005)
  decal(L, 0.16, y, 0, D / 2 - 0.08, g, 0.005)
  decal(0.16, D, y, -L / 2 + 0.08, 0, g, 0.005)
  decal(0.16, D, y, L / 2 - 0.08, 0, g, 0.005)
}

function walkway(g: THREE.Group, L: number, D: number) {
  decal(L, D, themed(mat(0x3f9e68, { roughness: 0.6, transparent: true }), 0.95, 0.85), 0, 0, g, 0.006)
  const w = M.white(), long = L >= D
  if (long) {
    decal(L, 0.12, w, 0, -D / 2 + 0.16, g, 0.007)
    decal(L, 0.12, w, 0, D / 2 - 0.16, g, 0.007)
    for (let k = -L / 2 + 2; k < L / 2 - 1; k += 5) footprints(g, k, 0, 0)
  } else {
    decal(0.12, D, w, -L / 2 + 0.16, 0, g, 0.007)
    decal(0.12, D, w, L / 2 - 0.16, 0, g, 0.007)
    for (let k = -D / 2 + 2; k < D / 2 - 1; k += 5) footprints(g, 0, k, Math.PI / 2)
  }
}

function footprints(g: THREE.Object3D, x: number, z: number, rot: number) {
  const w = M.white()
  for (const [dx, dz] of [[-0.25, -0.12], [0.2, 0.12]]) {
    const m = decal(0.32, 0.14, w, x + Math.cos(rot) * dx - Math.sin(rot) * dz, z + Math.sin(rot) * dx + Math.cos(rot) * dz, g, 0.008)
    m.rotation.z = -rot
  }
}

function crossing(g: THREE.Group, L: number, D: number) {
  decal(L, D, mat(0x2c3137, { roughness: 0.8 }), 0, 0, g, 0.009)
  const w = M.white(), along = D >= L // 차량이 지나가는 방향과 수직으로 줄을 긋는다
  if (along) for (let k = -D / 2 + 0.25; k < D / 2 - 0.2; k += 0.75) decal(L - 0.3, 0.38, w, 0, k + 0.19, g, 0.011)
  else for (let k = -L / 2 + 0.25; k < L / 2 - 0.2; k += 0.75) decal(0.38, D - 0.3, w, k + 0.19, 0, g, 0.011)
}

function speedSign(g: THREE.Group, L: number, D: number, kmh: number) {
  const t = canvasTexture(256, (c, s) => {
    c.fillStyle = '#ffffff'; c.beginPath(); c.arc(s / 2, s / 2, s / 2 - 4, 0, Math.PI * 2); c.fill()
    c.strokeStyle = '#d6332a'; c.lineWidth = 30; c.beginPath(); c.arc(s / 2, s / 2, s / 2 - 20, 0, Math.PI * 2); c.stroke()
    c.fillStyle = '#111'; c.font = 'bold 110px SUIT, system-ui, sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'
    c.fillText(String(kmh), s / 2, s / 2 + 6)
  })
  const face = new THREE.MeshStandardMaterial({ map: t, roughness: 0.4, transparent: true })
  cyl(0.035, 2.2, M.galv(), 0, 1.1, 0, g)
  const sign = new THREE.Mesh(new THREE.CircleGeometry(0.32, 32), face)
  sign.position.set(0, 2.2, 0.04)
  g.add(sign)
  const back = new THREE.Mesh(new THREE.CircleGeometry(0.32, 32), M.galv())
  back.position.set(0, 2.2, 0.035)
  back.rotation.y = Math.PI
  g.add(back)
  // 바닥 표시
  const fl = decal(Math.min(L, D), Math.min(L, D), new THREE.MeshStandardMaterial({ map: t, roughness: 0.6, transparent: true, opacity: 0.9 }), 0, 0, g, 0.009)
  fl.castShadow = false
}

function fence(g: THREE.Group, L: number, D: number) {
  if (L >= D) fenceRun(g, -L / 2, 0, L / 2, 0, 1.2)
  else fenceRun(g, 0, -D / 2, 0, D / 2, 1.2)
}

function speedBump(g: THREE.Group, L: number, D: number) {
  const along = L >= D, len = along ? L : D, wd = along ? D : L
  const n = Math.max(2, Math.round(len / 0.5)), seg = len / n
  const ya = new Batch(M.yellow(), g), bl = new Batch(M.black(), g)
  for (let i = 0; i < n; i++) {
    const c = -len / 2 + seg * (i + 0.5), b = i % 2 ? bl : ya
    // 가운데가 높은 단면 (3단)
    for (const [h, k] of [[0.03, 1], [0.055, 0.66], [0.07, 0.33]] as const) {
      if (along) b.box(seg - 0.01, h, wd * k, c, h / 2, 0)
      else b.box(wd * k, h, seg - 0.01, 0, h / 2, c)
    }
  }
  ya.done(); bl.done()
}

function oneWay(g: THREE.Group, L: number, D: number) {
  const w = M.white()
  const shaft = L * 0.6, head = L * 0.3
  decal(shaft, D * 0.25, w, -L / 2 + 0.05 + shaft / 2, 0, g, 0.009)
  const shape = new THREE.Shape()
  shape.moveTo(0, -D * 0.45); shape.lineTo(head, 0); shape.lineTo(0, D * 0.45); shape.closePath()
  const tri = new THREE.Mesh(new THREE.ShapeGeometry(shape), w)
  tri.rotation.x = -Math.PI / 2
  tri.position.set(-L / 2 + 0.05 + shaft - 0.02, 0.009, 0)
  g.add(tri)
}

function stopLine(g: THREE.Group, L: number, D: number) {
  decal(L, D, M.white(), 0, 0, g, 0.009)
  floorText(g, '정지', 0xf4f5f2, Math.min(L, 2.2), 0, (L >= D ? 1 : 0) * (D / 2 + 0.7))
}

function restricted(g: THREE.Group, L: number, D: number, label: string) {
  decal(L, D, themed(new THREE.MeshStandardMaterial({ map: hatchTex(L, D), roughness: 0.6, transparent: true, depthWrite: false }), 0.75, 0.45), 0, 0, g, 0.005)
  const red = mat(0xd6332a, { roughness: 0.5 })
  decal(L, 0.15, red, 0, -D / 2 + 0.075, g, 0.007)
  decal(L, 0.15, red, 0, D / 2 - 0.075, g, 0.007)
  decal(0.15, D, red, -L / 2 + 0.075, 0, g, 0.007)
  decal(0.15, D, red, L / 2 - 0.075, 0, g, 0.007)
  // 모서리 안전 콘 + 차단 체인
  const cone = mat(0xff6a13, { roughness: 0.5 })
  const pts = [[-L / 2, -D / 2], [L / 2, -D / 2], [L / 2, D / 2], [-L / 2, D / 2]]
  for (const [x, z] of pts) {
    const c = new THREE.Mesh(new THREE.ConeGeometry(0.18, 0.7, 16), cone)
    c.position.set(x, 0.35, z)
    c.castShadow = true
    g.add(c)
    box(0.36, 0.04, 0.36, M.black(), x, 0.02, z, g)
    box(0.25, 0.08, 0.25, M.white(), x, 0.42, z, g, false).scale.set(0.9, 1, 0.9)
  }
  for (let i = 0; i < 4; i++) {
    const [x0, z0] = pts[i], [x1, z1] = pts[(i + 1) % 4]
    const len = Math.hypot(x1 - x0, z1 - z0)
    const ch = new THREE.Mesh(new THREE.BoxGeometry(len, 0.03, 0.03), red)
    ch.position.set((x0 + x1) / 2, 0.6, (z0 + z1) / 2)
    ch.rotation.y = -Math.atan2(z1 - z0, x1 - x0)
    g.add(ch)
  }
  floorText(g, label, 0xd6332a, Math.min(L * 0.85, 6), 0, 0)
}

function mirror(g: THREE.Group, L: number, D: number) {
  void L; void D
  cyl(0.04, 2.6, mat(0xff6a13, { roughness: 0.5 }), 0, 1.3, 0, g)
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.35, 0.05, 10, 32), mat(0xff6a13, { roughness: 0.5 }))
  ring.position.set(0, 2.7, 0.08)
  g.add(ring)
  const glass = new THREE.Mesh(new THREE.SphereGeometry(0.6, 24, 12, 0, Math.PI * 2, 0, 0.62), mat(0xdfe8f2, { roughness: 0.05, metalness: 1 }))
  glass.rotation.x = Math.PI / 2
  glass.position.set(0, 2.7, -0.38)
  g.add(glass)
}
