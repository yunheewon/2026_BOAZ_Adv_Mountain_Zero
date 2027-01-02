import * as THREE from 'three'
import type { LayoutElement } from '../../src/types'
import { Batch, M, box, cyl, mat } from './materials'
import { buildPallet } from './fixtures'

/**
 * 이동 주체 3D 모델. 모델의 앞은 +x (엔진 각도 0° 방향)이다.
 * update() 로 이동 거리 · 속도 · 시각을 받아 바퀴 회전, 걸음, 경광등을 움직인다.
 */
export interface MoverState { dist: number; speed: number; time: number }
export interface MoverModel { root: THREE.Group; height: number; update(s: MoverState): void }

export function buildMover(el: LayoutElement): MoverModel {
  switch (el.type) {
    case 'worker': return worker()
    case 'truck': return truck(el.w, el.h)
    case 'agv': return agv(el.w, el.h)
    default: return forklift(el.w)
  }
}

function wheel(parent: THREE.Object3D, r: number, w: number, x: number, z: number) {
  const g = new THREE.Group()
  g.position.set(x, r, z)
  parent.add(g)
  cyl(r, w, M.rubber(), 0, 0, 0, g, 'z', 24)
  cyl(r * 0.55, w + 0.01, mat(0xd9dde2, { metalness: 0.6, roughness: 0.3 }), 0, 0, 0, g, 'z', 16)
  // 휠 볼트 — 회전이 눈에 보이게
  for (let k = 0; k < 4; k++) {
    const a = (k / 4) * Math.PI * 2
    box(0.04, 0.04, w + 0.02, M.darkSteel(), Math.cos(a) * r * 0.32, Math.sin(a) * r * 0.32, 0, g, false)
  }
  return g
}

function forklift(length: number): MoverModel {
  const root = new THREE.Group(), g = new THREE.Group()
  root.add(g)
  g.scale.setScalar(Math.max(0.7, Math.min(1.6, length / 2.7)))
  g.position.x = -0.35 // 포크까지 포함한 길이의 중심을 요소 중심에 맞춘다
  const body = mat(0xf2b632, { roughness: 0.35, metalness: 0.25 })
  const dark = mat(0x2b3038, { roughness: 0.45, metalness: 0.4 })
  box(1.55, 0.45, 1.08, body, -0.15, 0.55, 0, g)
  const cw = new THREE.Mesh(new THREE.CylinderGeometry(0.54, 0.54, 0.7, 24, 1, false, Math.PI, Math.PI), dark)
  cw.position.set(-0.92, 0.6, 0)
  cw.rotation.x = Math.PI / 2
  cw.castShadow = true
  g.add(cw)
  box(0.38, 0.7, 1.08, dark, -0.8, 0.6, 0, g)
  box(0.4, 0.08, 1.1, body, -0.15, 0.8, 0, g)
  box(0.75, 0.22, 0.9, body, -0.55, 0.92, 0, g)
  const seat = mat(0x22262c, { roughness: 0.8 })
  box(0.42, 0.1, 0.48, seat, -0.45, 1.08, 0, g)
  box(0.1, 0.5, 0.48, seat, -0.68, 1.3, 0, g)
  const sw = new THREE.Mesh(new THREE.TorusGeometry(0.15, 0.022, 8, 24), M.rubber())
  sw.position.set(0.08, 1.3, 0)
  sw.rotation.set(0.5, Math.PI / 2, 0)
  g.add(sw)
  cyl(0.025, 0.35, M.darkSteel(), 0.14, 1.12, 0, g)
  const og = new Batch(M.darkSteel(), g)
  for (const [px, pz] of [[-0.78, -0.47], [-0.78, 0.47], [0.22, -0.47], [0.22, 0.47]]) og.box(0.06, 1.25, 0.06, px, 1.43, pz)
  og.box(1.08, 0.05, 1.0, -0.28, 2.07, 0)
  for (let k = 0; k < 6; k++) og.box(1.0, 0.035, 0.03, -0.28, 2.11, -0.4 + k * 0.16)
  og.done()
  const beaconMat = new THREE.MeshStandardMaterial({ color: 0xff8a00, emissive: 0xff7a00, emissiveIntensity: 0.8, roughness: 0.3 })
  cyl(0.07, 0.1, beaconMat, -0.7, 2.17, 0, g)
  const wheels: THREE.Group[] = []
  for (const s of [-1, 1]) {
    wheels.push(wheel(g, 0.3, 0.24, 0.35, s * 0.5))
    wheels.push(wheel(g, 0.26, 0.22, -0.75, s * 0.5))
    box(0.06, 0.08, 0.02, mat(0xfff4c2, { emissive: 0xfff0b0, emissiveIntensity: 1 }), 0.22, 1.95, s * 0.47, g, false)
  }
  const mast = new Batch(mat(0x30353c, { roughness: 0.4, metalness: 0.6 }), g)
  for (const s of [-1, 1]) { mast.box(0.1, 2.35, 0.07, 0.62, 1.18, s * 0.34); mast.box(0.08, 2.25, 0.06, 0.67, 1.26, s * 0.25) }
  for (const yy of [0.25, 1.3, 2.33]) mast.box(0.06, 0.07, 0.78, 0.62, yy, 0)
  mast.done()
  // 포크 · 캐리지 · 적재물 (승강 부분)
  const carriage = new THREE.Group()
  g.add(carriage)
  const cb = new Batch(mat(0x30353c, { roughness: 0.4, metalness: 0.6 }), carriage)
  cb.box(0.05, 0.32, 0.9, 0.76, 0.34, 0)
  for (let k = 0; k < 5; k++) cb.box(0.03, 0.8, 0.03, 0.76, 0.9, -0.4 + k * 0.2)
  cb.box(0.03, 0.03, 0.9, 0.76, 1.3, 0)
  for (const s of [-0.28, 0.28]) { cb.box(1.15, 0.045, 0.11, 1.35, 0.09, s); cb.box(0.05, 0.45, 0.11, 0.79, 0.3, s) }
  cb.done()
  for (const s of [-0.12, 0.12]) box(0.012, 2.0, 0.03, mat(0x8a9099, { metalness: 0.8, roughness: 0.35 }), 0.7, 1.2, s, g, false)
  buildPallet(carriage, 1.38, 0.115, 0)
  const lg = new THREE.Group()
  lg.position.set(1.38, 0.275, 0)
  carriage.add(lg)
  const lb = new Batch(M.carton(1), lg)
  for (let l = 0; l < 2; l++) for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) lb.box(0.34, 0.26, 0.34, -0.36 + i * 0.36, 0.14 + l * 0.27, -0.36 + j * 0.36)
  lb.done()
  const wr = new THREE.Mesh(new THREE.BoxGeometry(1.12, 0.56, 1.12), M.wrap())
  wr.position.y = 0.28
  lg.add(wr)
  // 바닥에 비추는 파란 안전등 (블루 스팟)
  const spot = new THREE.Mesh(new THREE.CircleGeometry(0.28, 24), new THREE.MeshBasicMaterial({ color: 0x3aa0ff, transparent: true, opacity: 0.85, depthWrite: false }))
  spot.rotation.x = -Math.PI / 2
  spot.position.set(3.0, 0.05, 0)
  spot.renderOrder = 600
  g.add(spot)
  return {
    root,
    height: 2.3 * g.scale.x,
    update({ dist, speed, time }) {
      for (const w of wheels) w.rotation.z = -dist / 0.3
      const moving = speed > 0.05
      beaconMat.emissiveIntensity = moving ? (Math.sin(time * 9) > 0 ? 1.6 : 0.2) : 0.3
      spot.visible = moving
      carriage.position.y = moving ? 0.05 : 0.0
    },
  }
}

function worker(): MoverModel {
  const root = new THREE.Group()
  const pants = mat(0x2a3550, { roughness: 0.8 }), skin = mat(0xe7bb92, { roughness: 0.6 }), shirt = mat(0x37465f, { roughness: 0.8 })
  const vest = mat(0xff6a13, { roughness: 0.6 }), reflect = mat(0xe8ecef, { roughness: 0.2, metalness: 0.6 })
  const hipY = 0.86
  const legs: THREE.Group[] = []
  for (const s of [-1, 1]) {
    const leg = new THREE.Group()
    leg.position.set(0, hipY, s * 0.1)
    root.add(leg)
    const thigh = new THREE.Mesh(new THREE.CapsuleGeometry(0.075, 0.66, 4, 10), pants)
    thigh.position.y = -0.41
    thigh.castShadow = true
    leg.add(thigh)
    box(0.24, 0.1, 0.12, mat(0x2a2420, { roughness: 0.7 }), 0.04, -0.81, 0, leg)
    legs.push(leg)
  }
  const torso = new THREE.Group()
  torso.position.y = hipY
  root.add(torso)
  const chest = new THREE.Mesh(new THREE.CapsuleGeometry(0.17, 0.38, 4, 14), shirt)
  chest.position.y = 0.27
  chest.castShadow = true
  torso.add(chest)
  const v = new THREE.Mesh(new THREE.CylinderGeometry(0.19, 0.2, 0.48, 16, 1, true), vest)
  v.position.y = 0.27
  v.castShadow = true
  torso.add(v)
  for (const yy of [0.12, 0.34]) {
    const band = new THREE.Mesh(new THREE.CylinderGeometry(0.196, 0.2, 0.045, 16, 1, true), reflect)
    band.position.y = yy
    torso.add(band)
  }
  const arms: THREE.Group[] = []
  for (const s of [-1, 1]) {
    const arm = new THREE.Group()
    arm.position.set(0, 0.5, s * 0.25)
    torso.add(arm)
    const a = new THREE.Mesh(new THREE.CapsuleGeometry(0.055, 0.5, 4, 8), shirt)
    a.position.y = -0.28
    a.castShadow = true
    arm.add(a)
    const hand = new THREE.Mesh(new THREE.SphereGeometry(0.06, 10, 8), skin)
    hand.position.y = -0.58
    arm.add(hand)
    arm.rotation.x = s * 0.08
    arms.push(arm)
  }
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.12, 18, 14), skin)
  head.position.y = 0.7
  head.castShadow = true
  torso.add(head)
  const hatMat = mat(0xf6c519, { roughness: 0.35 })
  const hat = new THREE.Mesh(new THREE.SphereGeometry(0.135, 18, 10, 0, Math.PI * 2, 0, Math.PI / 2), hatMat)
  hat.position.y = 0.74
  hat.castShadow = true
  torso.add(hat)
  const brim = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.17, 0.015, 20), hatMat)
  brim.position.set(0.03, 0.74, 0)
  torso.add(brim)
  return {
    root,
    height: 1.75,
    update({ dist, speed }) {
      const amp = Math.min(1, speed / 1.0) * 0.55
      const ph = (dist / 1.4) * Math.PI * 2 // 보폭 1.4 m 당 한 주기
      legs[0].rotation.z = Math.sin(ph) * amp
      legs[1].rotation.z = -Math.sin(ph) * amp
      arms[0].rotation.z = -Math.sin(ph) * amp * 0.8
      arms[1].rotation.z = Math.sin(ph) * amp * 0.8
      torso.position.y = hipY + Math.abs(Math.cos(ph)) * 0.03 * (amp > 0 ? 1 : 0)
    },
  }
}

function truck(L: number, W: number): MoverModel {
  const root = new THREE.Group()
  const w = Math.min(2.5, W), cabL = Math.min(2.0, L * 0.3), boxL = L - cabL - 0.1
  const cab = mat(0x2f6fd0, { roughness: 0.35, metalness: 0.3 })
  box(L - 0.2, 0.25, w * 0.8, M.darkSteel(), 0, 0.65, 0, root)
  box(cabL, 1.6, w, cab, L / 2 - cabL / 2, 1.55, 0, root)
  box(0.04, 0.7, w * 0.85, mat(0x1b2530, { roughness: 0.05, metalness: 0.8 }), L / 2 + 0.005, 1.85, 0, root, false)
  box(boxL, 2.4, w, mat(0xeef1f4, { roughness: 0.5, metalness: 0.2 }), -L / 2 + boxL / 2, 2.0, 0, root)
  box(boxL + 0.02, 0.15, w + 0.02, mat(0x2f6fd0, { roughness: 0.4 }), -L / 2 + boxL / 2, 1.0, 0, root)
  const wheels: THREE.Group[] = []
  for (const s of [-1, 1]) for (const x of [L / 2 - cabL / 2, -L / 2 + 1.0, -L / 2 + 2.0])
    wheels.push(wheel(root, 0.45, 0.3, x, s * (w / 2 - 0.15)))
  for (const s of [-1, 1]) box(0.05, 0.12, 0.25, mat(0xfff4c2, { emissive: 0xfff0b0, emissiveIntensity: 1 }), L / 2 + 0.01, 0.9, s * (w / 2 - 0.25), root, false)
  return { root, height: 3.3, update({ dist }) { for (const wh of wheels) wh.rotation.z = -dist / 0.45 } }
}

function agv(L: number, W: number): MoverModel {
  const root = new THREE.Group()
  const body = mat(0xe9edf1, { roughness: 0.35, metalness: 0.3 })
  box(L, 0.3, W, body, 0, 0.2, 0, root)
  box(L + 0.02, 0.05, W + 0.02, mat(0x2f6fd0, { roughness: 0.4 }), 0, 0.3, 0, root)
  const strip = new THREE.MeshStandardMaterial({ color: 0x3aa0ff, emissive: 0x3aa0ff, emissiveIntensity: 1 })
  box(L + 0.03, 0.03, W + 0.03, strip, 0, 0.12, 0, root, false)
  cyl(0.08, 0.1, M.darkSteel(), L / 2 - 0.15, 0.4, 0, root)
  box(L * 0.25, 0.06, 0.04, mat(0xfff4c2, { emissive: 0xfff0b0, emissiveIntensity: 1 }), L / 2 + 0.01, 0.2, 0, root, false)
  // 위에 실은 카트
  const cart = new Batch(M.galv(), root)
  cart.box(L * 0.85, 0.04, W * 0.85, 0, 0.6, 0)
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) cart.box(0.04, 0.9, 0.04, sx * L * 0.4, 0.9, sz * W * 0.4)
  cart.box(L * 0.85, 0.03, W * 0.85, 0, 1.2, 0)
  cart.done()
  box(L * 0.6, 0.35, W * 0.6, M.carton(0), 0, 0.8, 0, root)
  return {
    root,
    height: 1.4,
    update({ time, speed }) { strip.emissiveIntensity = speed > 0.05 ? 0.6 + Math.abs(Math.sin(time * 4)) : 0.5 },
  }
}
