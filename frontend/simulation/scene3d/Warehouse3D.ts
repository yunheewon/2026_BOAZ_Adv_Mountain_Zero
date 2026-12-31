import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js'
import { GTAOPass } from 'three/addons/postprocessing/GTAOPass.js'
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js'
import type { LayoutElement } from '../../src/types'
import { buildFixture } from './fixtures'
import { buildMover, type MoverModel } from './movers'
import { concrete, disposeTree, mat } from './materials'

export type Track = [number, number, number][]
export interface RouteLeg { at: number; points: [number, number][] }
export interface Marker3D { id: string; x: number; y: number; severe: boolean; active: boolean }
/** 화면 좌표 변환 — HTML 이름표 · 마커를 3D 위치에 맞춰 놓을 때 쓴다 */
export type Project = (x: number, y: number, h?: number) => { left: number; top: number; visible: boolean }

interface Mover { el: LayoutElement; model: MoverModel; track: Track; dist: Float32Array; x: number; y: number }

// 기본 시점: 작업장을 화면과 나란히(도면과 같은 방향) 두고 위에서 살짝 비스듬히 내려다봄. 사용자가 드래그로 자유롭게 돌려 볼 수 있음
const DEFAULT_AZ = 0
const DEFAULT_EL = THREE.MathUtils.degToRad(60)

/** 밝은 화면 / 어두운 관제실 화면 색 설정 */
const THEMES = {
  // 밝은 화면: 조명을 낮추고 바닥을 연회색으로 — 흰 적재물 · 도장선 · 구역이 바래지 않게
  light: { bg: 0xdde3ea, ground: 0xc3cad3, floor: 0xdfe3e8, floorRough: 0.82, env: 0.4, sky: 0xf4f7fb, earth: 0x8a94a1, hemi: 0.6, sun: 2.0, wall: 0xc9d0d8, line: 0, pools: 0, exposure: 0.9 },
  dark: { bg: 0x141517, ground: 0x18191c, floor: 0x4d5056, floorRough: 0.85, env: 0.25, sky: 0xe2e5ea, earth: 0x26282b, hemi: 0.55, sun: 1.3, wall: 0x70747a, line: 0.55, pools: 0, exposure: 0.95 },
}
export type Theme = keyof typeof THEMES

/**
 * 시뮬레이션 재생용 3D 작업장.
 * React 와 떨어진 순수 three.js 클래스라 화면 갱신 없이 매 프레임 그린다.
 * 변화가 있을 때만 다시 그려(on-demand) 멈춰 있을 때는 GPU 를 거의 쓰지 않는다.
 */
export class Warehouse3D {
  readonly renderer: THREE.WebGLRenderer
  private scene = new THREE.Scene()
  private camera: THREE.PerspectiveCamera
  private controls: OrbitControls
  private composer: EffectComposer
  private ao: GTAOPass
  private sun: THREE.DirectionalLight
  private hemi: THREE.HemisphereLight
  private theme: Theme = 'light'
  private floorMat: THREE.MeshStandardMaterial | null = null
  private groundMat: THREE.MeshStandardMaterial | null = null
  private pools: THREE.InstancedMesh | null = null
  private world = new THREE.Group()
  private moverGroup = new THREE.Group()
  private routeGroup = new THREE.Group()
  private markerGroup = new THREE.Group()
  private selectRing: THREE.Mesh
  private movers = new Map<string, Mover>()
  private plan = { widthM: 40, heightM: 30 }
  private planKey = ''
  private dt = 0.25
  private time = 0
  private routeKey = ''
  private routes: Record<string, RouteLeg[]> = {}
  private routeId: string | null = null
  private markers: Marker3D[] = []
  private dirty = true
  private raf = 0
  private resizeObs: ResizeObserver
  private fly: { from: [THREE.Vector3, THREE.Vector3]; to: [THREE.Vector3, THREE.Vector3]; start: number; ms: number } | null = null
  private frameTimes: number[] = []
  private degraded = false
  onRender: ((project: Project) => void) | null = null

  private host: HTMLElement

  constructor(host: HTMLElement) {
    this.host = host
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = THREE.PCFSoftShadowMap
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 0.95
    renderer.domElement.style.display = 'block'
    host.appendChild(renderer.domElement)
    this.renderer = renderer

    const scene = this.scene
    scene.background = new THREE.Color(0xdde3ea)
    const pmrem = new THREE.PMREMGenerator(renderer)
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
    pmrem.dispose()
    scene.environmentIntensity = 0.55
    scene.add(this.world, this.moverGroup, this.routeGroup, this.markerGroup)

    this.hemi = new THREE.HemisphereLight(0xf4f7fb, 0x9aa3ad, 0.9)
    scene.add(this.hemi)
    const sun = new THREE.DirectionalLight(0xfff6e8, 2.6)
    sun.castShadow = true
    sun.shadow.bias = -0.0003
    sun.shadow.normalBias = 0.02
    sun.shadow.radius = 3
    scene.add(sun, sun.target)
    this.sun = sun

    // near 를 1 m 로 두어 멀리서 볼 때도 깊이 정밀도를 확보한다 (0.1 m 이면 바닥 표시가 줄무늬로 깨짐)
    this.camera = new THREE.PerspectiveCamera(36, 1, 1, 1500)
    const controls = new OrbitControls(this.camera, renderer.domElement)
    controls.enableDamping = true
    controls.dampingFactor = 0.12
    controls.screenSpacePanning = false
    controls.maxPolarAngle = THREE.MathUtils.degToRad(84)
    controls.minDistance = 3
    controls.addEventListener('change', () => { this.dirty = true })
    controls.addEventListener('start', () => { this.fly = null })
    this.controls = controls

    this.composer = new EffectComposer(renderer)
    this.composer.addPass(new RenderPass(scene, this.camera))
    this.ao = new GTAOPass(scene, this.camera, 1, 1)
    this.ao.updateGtaoMaterial({ radius: 0.4, distanceExponent: 1.5, thickness: 1.2, scale: 1.2, samples: 16 })
    this.ao.blendIntensity = 0.55
    this.composer.addPass(this.ao)
    this.composer.addPass(new OutputPass())

    const ring = new THREE.Mesh(new THREE.RingGeometry(1.1, 1.3, 48), new THREE.MeshBasicMaterial({ color: 0x1f5ed8, transparent: true, opacity: 0.9, depthWrite: false }))
    ring.rotation.x = -Math.PI / 2
    ring.position.y = 0.05
    ring.renderOrder = 600
    ring.visible = false
    scene.add(ring)
    this.selectRing = ring

    this.resizeObs = new ResizeObserver(() => this.resize())
    this.resizeObs.observe(host)
    this.resize()
    this.loop = this.loop.bind(this)
    this.raf = requestAnimationFrame(this.loop)
  }

  // ---------- 장면 구성 ----------
  setLayout(plan: { widthM: number; heightM: number }, elements: LayoutElement[], tracks: Record<string, Track>, dt: number) {
    disposeTree(this.world); this.world.clear()
    disposeTree(this.moverGroup); this.moverGroup.clear()
    this.movers.clear()
    this.plan = { widthM: plan.widthM, heightM: plan.heightM }
    this.dt = dt
    const { widthM: W, heightM: H } = plan

    const floor = concrete().clone()
    floor.wrapS = floor.wrapT = THREE.RepeatWrapping
    floor.repeat.set(W / 12, H / 12)
    floor.needsUpdate = true
    this.floorMat = new THREE.MeshStandardMaterial({ map: floor, roughness: 0.82 })
    const slab = new THREE.Mesh(new THREE.BoxGeometry(W, 0.2, H), [mat(0x9aa3ad), mat(0x9aa3ad), this.floorMat, mat(0x9aa3ad), mat(0x9aa3ad), mat(0x9aa3ad)])
    slab.position.set(W / 2, -0.1, H / 2)
    slab.receiveShadow = true
    this.world.add(slab)
    this.groundMat = new THREE.MeshStandardMaterial({ color: 0xc3cad3, roughness: 1 })
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(W * 6 + 200, H * 6 + 200), this.groundMat)
    ground.rotation.x = -Math.PI / 2
    ground.position.set(W / 2, -0.2, H / 2)
    ground.receiveShadow = true
    this.world.add(ground)
    // 천장 조명이 바닥에 만드는 빛 웅덩이 (어두운 화면에서만). 실제 조명 대신 가벼운 원판으로 표현
    const glow = new THREE.CanvasTexture((() => {
      const c = document.createElement('canvas'); c.width = c.height = 128
      const g = c.getContext('2d')!, gr = g.createRadialGradient(64, 64, 0, 64, 64, 64)
      gr.addColorStop(0, 'rgba(255,240,214,1)'); gr.addColorStop(1, 'rgba(255,240,214,0)')
      g.fillStyle = gr; g.fillRect(0, 0, 128, 128); return c
    })())
    const step = 12, nx = Math.max(1, Math.round(W / step)), nz = Math.max(1, Math.round(H / step))
    const pools = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ map: glow, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }), nx * nz)
    let k = 0
    for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++)
      pools.setMatrixAt(k++, new THREE.Matrix4().compose(new THREE.Vector3((i + 0.5) * W / nx, 0.045, (j + 0.5) * H / nz), new THREE.Quaternion(), new THREE.Vector3(step * 1.1, 1, step * 1.1)))
    pools.renderOrder = 500 // 바닥 표시 위에 빛을 더한다
    this.world.add(pools)
    this.pools = pools

    for (const el of elements) {
      const track = tracks[el.id]
      if (track?.length) {
        const model = buildMover(el)
        this.moverGroup.add(model.root)
        const dist = new Float32Array(track.length)
        for (let i = 1; i < track.length; i++) dist[i] = dist[i - 1] + Math.hypot(track[i][0] - track[i - 1][0], track[i][1] - track[i - 1][1])
        this.movers.set(el.id, { el, model, track, dist, x: track[0][0], y: track[0][1] })
      } else {
        const obj = buildFixture(el)
        if (obj) this.world.add(obj)
      }
    }

    // 그림자 범위를 작업장 크기에 맞춘다
    const span = Math.max(W, H)
    this.sun.position.set(W / 2 + span * 0.45, span * 0.9, H / 2 + span * 0.35)
    this.sun.target.position.set(W / 2, 0, H / 2)
    const c = this.sun.shadow.camera
    const half = span * 0.75
    Object.assign(c, { left: -half, right: half, top: half, bottom: -half, near: 1, far: span * 3 })
    c.updateProjectionMatrix()
    const size = span > 80 ? 4096 : span > 40 ? 3072 : 2048
    if (this.sun.shadow.mapSize.x !== size) {
      this.sun.shadow.mapSize.set(size, size)
      this.sun.shadow.map?.dispose()
      this.sun.shadow.map = null
    }
    this.controls.maxDistance = span * 3
    // 큰 작업장일수록 그림자 한 칸이 커져 줄무늬(shadow acne)가 생기므로 보정값을 키운다
    this.sun.shadow.normalBias = 0.02 * Math.max(1, span / 40)
    this.sun.shadow.bias = -0.0003 * Math.max(1, span / 60)
    this.routeKey = ''
    // 작업장 크기가 바뀔 때만 시점을 처음으로 돌린다 (기준안 ↔ 시험안 전환 때는 보던 시점 유지)
    this.applyTheme()
    const key = `${W}x${H}`
    if (key !== this.planKey) { this.planKey = key; this.resetView(false) }
    this.applyTime()
  }

  setTracks(tracks: Record<string, Track>, routes: Record<string, RouteLeg[]>) {
    for (const [id, m] of this.movers) {
      const track = tracks[id]
      if (!track?.length) continue
      m.track = track
      m.dist = new Float32Array(track.length)
      for (let i = 1; i < track.length; i++) m.dist[i] = m.dist[i - 1] + Math.hypot(track[i][0] - track[i - 1][0], track[i][1] - track[i - 1][1])
    }
    this.routes = routes
    this.routeKey = ''
    this.applyTime()
  }

  setTime(t: number) {
    if (t === this.time) return
    this.time = t
    this.applyTime()
  }

  setRoute(id: string | null) {
    if (id === this.routeId) return
    this.routeId = id
    this.routeKey = ''
    this.applyTime()
  }

  setMarkers(markers: Marker3D[]) {
    const key = JSON.stringify(markers)
    if (key === JSON.stringify(this.markers)) return
    this.markers = markers
    disposeTree(this.markerGroup); this.markerGroup.clear()
    for (const mk of markers) {
      const color = mk.severe ? 0xe5484d : 0xf08c00
      const g = new THREE.Group()
      g.position.set(mk.x, 0.055, mk.y)
      g.userData.active = mk.active
      const rad = mk.active ? 2.2 : 1.6
      const ring = new THREE.Mesh(new THREE.RingGeometry(rad - 0.12, rad, 56), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.9, depthWrite: false }))
      const disk = new THREE.Mesh(new THREE.CircleGeometry(rad, 56), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.16, depthWrite: false }))
      for (const m of [ring, disk]) { m.rotation.x = -Math.PI / 2; m.renderOrder = 600; g.add(m) }
      this.markerGroup.add(g)
    }
    this.dirty = true
  }

  setTheme(theme: Theme) {
    if (theme === this.theme) return
    this.theme = theme
    this.applyTheme()
  }

  private applyTheme() {
    const t = THEMES[this.theme]
    ;(this.scene.background as THREE.Color).setHex(t.bg)
    this.scene.environmentIntensity = t.env
    this.hemi.color.setHex(t.sky)
    this.hemi.groundColor.setHex(t.earth)
    this.hemi.intensity = t.hemi
    this.sun.intensity = t.sun
    this.renderer.toneMappingExposure = t.exposure
    this.groundMat?.color.setHex(t.ground)
    if (this.floorMat) { this.floorMat.color.setHex(t.floor); this.floorMat.roughness = t.floorRough }
    if (this.pools) {
      ;(this.pools.material as THREE.MeshBasicMaterial).opacity = t.pools
      this.pools.visible = t.pools > 0
    }
    // 바닥 도장선은 어두운 화면에서 은은하게 빛나게 한다
    this.world.traverse(o => {
      const mesh = o as THREE.Mesh
      const ms = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : []
      for (const m of ms) {
        if (m.userData.themeWall) (m as THREE.MeshStandardMaterial).color.setHex(t.wall)
        if (m.userData.op) m.opacity = m.userData.op[this.theme === 'dark' ? 1 : 0]
        // 바닥 도장선은 어두운 화면에서 은은하게 빛나게 한다
        if (m.userData.glow) { const s = m as THREE.MeshStandardMaterial; s.emissive.setHex(m.userData.glow); s.emissiveIntensity = t.line }
      }
    })
    this.dirty = true
  }

  // ---------- 카메라 ----------
  resetView(animate = true) {
    const { widthM: W, heightM: H } = this.plan
    const dir = new THREE.Vector3(Math.sin(DEFAULT_AZ) * Math.cos(DEFAULT_EL), Math.sin(DEFAULT_EL), Math.cos(DEFAULT_AZ) * Math.cos(DEFAULT_EL))
    // 바닥 네 모서리(+ 랙 높이)가 모두 화면 안에 들어오도록 거리와 중심을 맞춘다 (원근 때문에 앞쪽이 더 커 보임)
    const corners: THREE.Vector3[] = []
    for (const x of [0, W]) for (const z of [0, H]) for (const y of [0, 4.6]) corners.push(new THREE.Vector3(x, y, z))
    const cam = this.camera.clone()
    const target = new THREE.Vector3(W / 2, 0, H / 2)
    const extent = (dist: number) => {
      cam.position.copy(target).addScaledVector(dir, dist)
      cam.lookAt(target)
      cam.updateMatrixWorld()
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity
      for (const c of corners) {
        const p = c.clone().project(cam)
        minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x); minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y)
      }
      return { minX, maxX, minY, maxY }
    }
    const right = new THREE.Vector3(Math.cos(DEFAULT_AZ), 0, -Math.sin(DEFAULT_AZ))
    const forward = new THREE.Vector3(-Math.sin(DEFAULT_AZ), 0, -Math.cos(DEFAULT_AZ))
    let dist = Math.max(W, H)
    for (let pass = 0; pass < 4; pass++) {
      let lo = 2, hi = Math.max(W, H) * 6
      for (let k = 0; k < 30; k++) {
        const mid = (lo + hi) / 2, e = extent(mid)
        if (Math.max(-e.minX, e.maxX, -e.minY, e.maxY) > 0.96) lo = mid; else hi = mid
      }
      dist = hi
      const e = extent(dist)
      // 화면 가운데에 오도록 중심을 옮긴다 (ndc 오프셋을 대략 m 로 환산)
      const halfH = Math.tan(THREE.MathUtils.degToRad(cam.fov / 2)) * dist
      target.addScaledVector(right, ((e.minX + e.maxX) / 2) * halfH * cam.aspect)
      target.addScaledVector(forward, ((e.minY + e.maxY) / 2) * halfH / Math.sin(DEFAULT_EL))
    }
    const pos = target.clone().addScaledVector(dir, dist)
    this.flyTo(pos, target, animate)
  }

  /** 배치도 좌표(m) 지점으로 카메라를 옮긴다. 현재 보는 방향은 유지한다 */
  focus(x: number, y: number, distance = 22) {
    const target = new THREE.Vector3(x, 0, y)
    const dir = this.camera.position.clone().sub(this.controls.target).normalize()
    if (dir.y < 0.35) { dir.y = 0.35; dir.normalize() }
    this.flyTo(target.clone().add(dir.multiplyScalar(distance)), target, true)
  }

  zoom(factor: number) {
    const t = this.controls.target
    const off = this.camera.position.clone().sub(t)
    const len = THREE.MathUtils.clamp(off.length() / factor, this.controls.minDistance, this.controls.maxDistance)
    this.flyTo(t.clone().add(off.setLength(len)), t.clone(), true)
  }

  /** 시점을 수평으로 90° 돌린다 */
  rotate(deg = 90) {
    const t = this.controls.target
    const off = this.camera.position.clone().sub(t).applyAxisAngle(new THREE.Vector3(0, 1, 0), THREE.MathUtils.degToRad(deg))
    this.flyTo(t.clone().add(off), t.clone(), true)
  }

  private flyTo(pos: THREE.Vector3, target: THREE.Vector3, animate: boolean) {
    if (!animate) {
      this.camera.position.copy(pos)
      this.controls.target.copy(target)
      this.controls.update()
      this.dirty = true
      return
    }
    this.fly = { from: [this.camera.position.clone(), this.controls.target.clone()], to: [pos, target], start: performance.now(), ms: 650 }
  }

  // ---------- 매 프레임 ----------
  private applyTime() {
    const frame = this.time / this.dt
    const i = Math.max(0, Math.floor(frame)), f = frame - i
    for (const m of this.movers.values()) {
      const tr = m.track
      const a = tr[Math.min(i, tr.length - 1)], b = tr[Math.min(i + 1, tr.length - 1)]
      const x = a[0] + (b[0] - a[0]) * f, y = a[1] + (b[1] - a[1]) * f
      let d = b[2] - a[2]
      d = ((d + 540) % 360) - 180 // 가까운 쪽으로 돈다
      const ang = a[2] + d * f
      m.x = x; m.y = y
      m.model.root.position.set(x, 0, y)
      m.model.root.rotation.y = -THREE.MathUtils.degToRad(ang)
      const ia = Math.min(i, m.dist.length - 1), ib = Math.min(i + 1, m.dist.length - 1)
      const dist = m.dist[ia] + (m.dist[ib] - m.dist[ia]) * f
      const speed = (m.dist[ib] - m.dist[ia]) / this.dt
      m.model.update({ dist, speed, time: this.time })
    }
    const sel = this.routeId ? this.movers.get(this.routeId) : undefined
    this.selectRing.visible = !!sel
    if (sel) {
      this.selectRing.position.set(sel.x, 0.05, sel.y)
      const s = sel.el.type === 'worker' ? 0.6 : sel.el.type === 'truck' ? 3 : 1.4
      this.selectRing.scale.setScalar(s)
    }
    this.updateRoute()
    this.dirty = true
  }

  private updateRoute() {
    const legs = this.routeId ? this.routes[this.routeId] : undefined
    const leg = legs?.findLast(r => r.at <= this.time)
    const key = this.routeId && leg ? `${this.routeId}@${leg.at}` : ''
    if (key === this.routeKey) return
    this.routeKey = key
    disposeTree(this.routeGroup); this.routeGroup.clear()
    if (!leg || leg.points.length < 2) return
    const dashMat = new THREE.MeshBasicMaterial({ color: 0x1f5ed8 })
    const dashes: THREE.Matrix4[] = []
    const pts = leg.points
    for (let k = 0; k < pts.length - 1; k++) {
      const [ax, ay] = pts[k], [bx, by] = pts[k + 1]
      const len = Math.hypot(bx - ax, by - ay)
      if (len < 1e-3) continue
      const ux = (bx - ax) / len, uy = (by - ay) / len, rot = -Math.atan2(uy, ux)
      for (let s = 0; s < len; s += 1.0) {
        const seg = Math.min(0.6, len - s)
        const c = s + seg / 2
        dashes.push(new THREE.Matrix4().compose(new THREE.Vector3(ax + ux * c, 0.05, ay + uy * c), new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), rot), new THREE.Vector3(seg, 1, 1)))
      }
    }
    const inst = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 0.01, 0.18), dashMat, dashes.length)
    dashes.forEach((m, k) => inst.setMatrixAt(k, m))
    this.routeGroup.add(inst)
    const [ex, ey] = pts[pts.length - 1]
    const pin = new THREE.Group()
    pin.position.set(ex, 0, ey)
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.35, 0.5, 32), dashMat)
    ring.rotation.x = -Math.PI / 2
    ring.position.y = 0.05
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 1.2, 8), dashMat)
    pole.position.y = 0.6
    const ball = new THREE.Mesh(new THREE.SphereGeometry(0.13, 16, 12), dashMat)
    ball.position.y = 1.25
    pin.add(ring, pole, ball)
    this.routeGroup.add(pin)
  }

  private loop(now: number) {
    this.raf = requestAnimationFrame(this.loop)
    if (this.fly) {
      const k = Math.min(1, (now - this.fly.start) / this.fly.ms), e = 1 - Math.pow(1 - k, 3)
      this.camera.position.lerpVectors(this.fly.from[0], this.fly.to[0], e)
      this.controls.target.lerpVectors(this.fly.from[1], this.fly.to[1], e)
      if (k >= 1) this.fly = null
      this.dirty = true
    }
    const moved = this.controls.update()
    // 선택된 이벤트 마커는 은은하게 깜빡인다
    for (const g of this.markerGroup.children) {
      if (!g.userData.active) continue
      const s = 1 + 0.08 * Math.sin(now / 220)
      g.scale.set(s, 1, s)
      this.dirty = true
    }
    if (!this.dirty && !moved) return
    this.dirty = false
    const t0 = performance.now()
    if (this.degraded) this.renderer.render(this.scene, this.camera)
    else this.composer.render()
    this.adapt(performance.now() - t0, now)
    this.onRender?.(this.project)
  }

  /** 느린 PC 에서는 주변 음영(AO)을 끄고 해상도를 낮춰 끊김을 막는다 */
  private lastFrame = 0
  private adapt(cost: number, now: number) {
    if (this.degraded) return
    const gap = this.lastFrame ? now - this.lastFrame : 16
    this.lastFrame = now
    if (gap > 100) return // 쉬었다 다시 그린 프레임은 제외
    this.frameTimes.push(Math.max(cost, gap))
    if (this.frameTimes.length < 40) return
    const avg = this.frameTimes.reduce((a, b) => a + b, 0) / this.frameTimes.length
    this.frameTimes = []
    if (avg > 30) {
      this.degraded = true
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.25))
      this.resize()
    }
  }

  project: Project = (x, y, h = 0) => {
    const v = new THREE.Vector3(x, h, y).project(this.camera)
    const r = this.renderer.domElement
    return {
      left: (v.x + 1) / 2 * r.clientWidth,
      top: (1 - v.y) / 2 * r.clientHeight,
      visible: v.z < 1 && Math.abs(v.x) < 1.2 && Math.abs(v.y) < 1.2,
    }
  }

  moverAnchor(id: string) {
    const m = this.movers.get(id)
    return m ? { x: m.x, y: m.y, h: m.model.height + 0.35 } : null
  }

  private resize() {
    const w = Math.max(1, this.host.clientWidth), h = Math.max(1, this.host.clientHeight)
    this.renderer.setSize(w, h)
    this.composer.setPixelRatio(this.renderer.getPixelRatio())
    this.composer.setSize(w, h)
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
    this.dirty = true
  }

  /** 장면 이미지 (보고서 · 공유용) */
  snapshot() {
    if (this.degraded) this.renderer.render(this.scene, this.camera)
    else this.composer.render()
    return this.renderer.domElement.toDataURL('image/png')
  }

  dispose() {
    cancelAnimationFrame(this.raf)
    this.resizeObs.disconnect()
    this.controls.dispose()
    disposeTree(this.scene)
    this.composer.dispose()
    this.scene.environment?.dispose()
    this.renderer.dispose()
    this.renderer.domElement.remove()
  }
}
