import { useState, type FormEvent } from 'react'
import { GlobalNav } from '../components/GlobalNav'
import { Button } from '../components/Button'
import { signup } from '../api/forksight'
import { navigate, paths, useRoute } from '../router'
import { useAppState } from '../state/AppState'
import './pages.css'

const ID_RULE = /^[a-z0-9_]{4,20}$/

/** 회원가입 — 누구나 계정을 만들어 바로 사용할 수 있게. 로그인 화면과 같은 카드 스타일 */
export function SignupPage() {
  const { signIn } = useAppState()
  const { query } = useRoute()
  const next = query.get('next') ?? undefined
  const [name, setName] = useState('')
  const [userId, setUserId] = useState('')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [touched, setTouched] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  // 입력값 확인 (제출을 한 번 누른 뒤부터 칸 아래에 표시)
  const errors = {
    name: name.trim() ? '' : '이름을 입력하세요.',
    userId: ID_RULE.test(userId) ? '' : '영문 소문자 · 숫자 · _ 로 4~20자',
    pw: pw.length >= 8 && /[a-zA-Z]/.test(pw) && /\d/.test(pw) ? '' : '영문과 숫자를 섞어 8자 이상',
    pw2: pw2 && pw2 === pw ? '' : '비밀번호가 일치하지 않습니다.',
  }
  const invalid = Object.values(errors).some(Boolean)
  const show = (key: keyof typeof errors) => touched && !!errors[key]

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setTouched(true)
    if (invalid) return
    setBusy(true)
    setError('')
    try {
      const user = await signup({ name: name.trim(), userId, password: pw })
      signIn(user.name)
      navigate(next || paths.workspaces, { replace: true })
    } catch {
      setError('가입하지 못했습니다. 잠시 후 다시 시도하세요.')
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <GlobalNav />
      <main className="login">
        <form className="login__card fs-card" onSubmit={submit} noValidate>
          <h1 className="login__title">Forksight 회원가입</h1>
          <p className="login__lead">계정을 만들면 작업장과 시뮬레이션 결과를 저장해 둘 수 있습니다.</p>
          {error && <p className="login__error" role="alert">{error}</p>}
          <label className="login__field">
            <span>이름</span>
            <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" aria-invalid={show('name')} />
            {show('name') && <small className="is-error">{errors.name}</small>}
          </label>
          <label className="login__field">
            <span>아이디</span>
            <input value={userId} onChange={(e) => setUserId(e.target.value.toLowerCase())} autoComplete="username" aria-invalid={show('userId')} />
            <small className={show('userId') ? 'is-error' : ''}>영문 소문자 · 숫자 · _ 로 4~20자</small>
          </label>
          <label className="login__field">
            <span>비밀번호</span>
            <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" aria-invalid={show('pw')} />
            <small className={show('pw') ? 'is-error' : ''}>영문과 숫자를 섞어 8자 이상</small>
          </label>
          <label className="login__field">
            <span>비밀번호 확인</span>
            <input type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" aria-invalid={show('pw2')} />
            {show('pw2') && <small className="is-error">{errors.pw2}</small>}
          </label>
          <Button variant="primary" size="lg" type="submit" disabled={busy} className="login__submit">
            {busy ? '가입 중…' : '가입하고 시작하기'}
          </Button>
          <p className="login__switch">
            이미 계정이 있으신가요? <a href={`#${paths.login(next)}`}>로그인</a>
          </p>
        </form>
      </main>
    </div>
  )
}
