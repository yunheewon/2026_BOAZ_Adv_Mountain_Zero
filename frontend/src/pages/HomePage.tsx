import { useRef, useState } from 'react'
import cardUpload from '../assets/home/card-upload.png'
import cardTemplate from '../assets/home/card-template.png'
import cardEmpty from '../assets/home/card-empty.png'
import { GlobalNav } from '../components/GlobalNav'
import { Modal } from '../components/Modal'
import { Button } from '../components/Button'
import { uploadFloorPlan } from '../api/forksight'
import { navigate, paths } from '../router'
import { useAppState } from '../state/AppState'
import './home.css'

/** Figma "01 / 홈 · 비로그인 시작" · "01b / 홈 · 로그인" */
export function HomePage() {
  const { createWorkspace } = useAppState()
  const fileRef = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [guideOpen, setGuideOpen] = useState(false)

  const onFile = async (file: File | undefined) => {
    if (!file) return
    setUploading(true)
    setError(null)
    try {
      const { plan, elements } = await uploadFloorPlan(file)
      const id = createWorkspace({
        name: file.name.replace(/\.[^.]+$/, '').replace(/_/g, ' '),
        status: 'ready',
        plan,
        elements,
      })
      navigate(paths.plan(id))
    } catch (e) {
      setError(e instanceof Error ? e.message : '도면을 불러오지 못했습니다.')
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const startEmpty = () => {
    const id = createWorkspace({
      plan: { fileName: '없음', widthM: 60, heightM: 40, gridM: 1, rotation: 0 },
      elements: [],
    })
    navigate(paths.layout(id))
  }

  const onCard = (key: CardKey) => {
    if (key === 'upload') fileRef.current?.click()
    else if (key === 'template') navigate(paths.templates)
    else startEmpty()
  }

  return (
    <div className="home">
      <GlobalNav active="home" />
      <main className="home__main">
        <header className="home__intro">
          <h1 className="home__title">작업장 위험을 미리 확인하고 더 나은 배치를 찾으세요</h1>
          <p className="home__desc">작업장을 구성하고 지게차·작업자 이동을 시뮬레이션해 개선안을 비교할 수 있습니다.</p>
        </header>

        <div className="home__cards">
          {CARDS.map((c) => (
            <button
              key={c.key}
              type="button"
              className={`home-card home-card--${c.key}`}
              onClick={() => onCard(c.key)}
              disabled={c.key === 'upload' && uploading}
            >
              <span className="home-card__text">
                <span className="home-card__title">{c.title}</span>
                <span className="home-card__desc">
                  {c.desc[0]}
                  <br />
                  {c.desc[1]}
                </span>
                <span className="home-card__cta">
                  {c.key === 'upload' && uploading ? '불러오는 중…' : c.title}
                  <ArrowRight />
                </span>
              </span>
              <img className="home-card__image" src={c.image} width={560} height={560} alt="" />
            </button>
          ))}
          <input
            ref={fileRef}
            type="file"
            accept="image/*,.pdf,.dxf,.dwg"
            className="visually-hidden"
            onChange={(e) => onFile(e.target.files?.[0])}
          />
        </div>
        {error && <p className="home__error">{error}</p>}

        <div className="home__more">
          <button type="button" className="home__guide-link" onClick={() => setGuideOpen(true)}>
            사용 방법 보기
            <ArrowRight />
          </button>
        </div>
      </main>

      {guideOpen && (
        <Modal labelledBy="home-guide-title" onClose={() => setGuideOpen(false)} className="home-guide">
          <h2 id="home-guide-title" className="home-guide__title">
            사용 방법
          </h2>
          <ol className="home-guide__steps">
            {GUIDE_STEPS.map(([title, body]) => (
              <li key={title}>
                <strong>{title}</strong>
                <span>{body}</span>
              </li>
            ))}
          </ol>
          <div className="fs-dialog-actions">
            <Button onClick={() => setGuideOpen(false)}>닫기</Button>
          </div>
        </Modal>
      )}
    </div>
  )
}

type CardKey = 'upload' | 'template' | 'empty'

const CARDS: { key: CardKey; title: string; desc: [string, string]; image: string }[] = [
  { key: 'upload', title: '도면 업로드', desc: ['보유한 도면을 올려 작업장을', '구성해보세요.'], image: cardUpload },
  { key: 'template', title: '템플릿 선택', desc: ['기본 구조가 준비된 템플릿으로', '빠르게 시작하세요.'], image: cardTemplate },
  { key: 'empty', title: '빈 작업장', desc: ['크기와 형태를 직접 설정해', '작업장을 새로 만들어보세요.'], image: cardEmpty },
]

const GUIDE_STEPS: [string, string][] = [
  ['작업장 만들기', '도면을 올리거나 템플릿·빈 작업장으로 시작합니다.'],
  ['배치', '왼쪽 레이아웃 요소를 끌어 놓아 선반, 통로, 지게차, 작업자를 배치합니다.'],
  ['시뮬레이션', '실행 시간을 정하고 지게차·작업자 이동을 시뮬레이션합니다.'],
  ['결과 분석', '위험 이벤트가 발생한 위치와 시간, 유형을 확인합니다.'],
  ['최적 운영안', '기준안과 개선안의 안전·효율 변화를 비교합니다.'],
]

function ArrowRight() {
  return (
    <svg className="home__arrow" width="16" height="16" viewBox="0 0 20 20" fill="none" aria-hidden>
      <path d="M4 10h11m-4.5-4.5L15 10l-4.5 4.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
