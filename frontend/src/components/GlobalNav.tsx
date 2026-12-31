import logo from '../assets/brand/forksight-logo.png'
import logoDark from '../assets/brand/forksight-logo-dark.png'
import userIcon from '../assets/figma/icons/nav-user.svg'
import { navigate, paths, useRoute } from '../router'
import { useAppState } from '../state/AppState'
import { useTheme, type Theme } from '../theme'
import { Menu } from './Menu'
import { Caret } from './Caret'
import './components.css'

/** Figma "Component / Global Navigation" — 64px 공통 상단 메뉴 */
export function GlobalNav({ active }: { active?: 'home' | 'workspaces' }) {
  const { user, signOut } = useAppState()
  const route = useRoute()
  const { theme, setTheme } = useTheme()

  return (
    <header className="fs-topbar">
      <a className="fs-topbar__brand" href="#/" aria-label="Forksight 홈">
        <img className="fs-topbar__logo" src={theme === 'dark' ? logoDark : logo} width={141} height={28} alt="Forksight" />
      </a>
      <span className="fs-topbar__divider" aria-hidden />
      <nav className="fs-topbar__nav" aria-label="주 메뉴">
        <a href="#/" className={`fs-topbar__link fs-topbar__link--home ${active === 'home' ? 'is-active' : ''}`}>
          <span>홈</span>
        </a>
        <a
          href="#/workspaces"
          className={`fs-topbar__link fs-topbar__link--list ${active === 'workspaces' ? 'is-active' : ''}`}
        >
          <span>작업 내역</span>
        </a>
      </nav>
      <div className="fs-topbar__right">
        <Menu<Theme>
          align="right"
          value={theme}
          items={[
            { value: 'light', label: '라이트 모드' },
            { value: 'dark', label: '다크 모드' },
          ]}
          onSelect={setTheme}
          trigger={({ toggle, open }) => (
            <button
              className="fs-topbar__theme"
              onClick={toggle}
              aria-expanded={open}
              aria-label={`화면 테마: ${theme === 'dark' ? '다크 모드' : '라이트 모드'}`}
              title="화면 테마"
            >
              {theme === 'dark' ? <MoonIcon /> : <SunIcon />}
            </button>
          )}
        />
        {user ? (
          <Menu
            align="right"
            items={[{ value: 'logout', label: '로그아웃' }]}
            onSelect={() => {
              signOut()
              navigate(paths.home)
            }}
            footer={<span className="fs-menu__note">{user.name} 계정으로 로그인됨</span>}
            trigger={({ toggle, open }) => (
              <button className="fs-topbar__util fs-topbar__user" onClick={toggle} aria-expanded={open}>
                <img src={userIcon} width={20} height={20} alt="" />
                <span>{user.name}</span>
                <span className="fs-topbar__caret">
                  <Caret size={14} />
                </span>
              </button>
            )}
          />
        ) : (
          // 로그인하지 않았을 때는 계정 이름 대신 '로그인' — 누르면 바로 로그인 화면으로
          <button className="fs-topbar__util fs-topbar__user" onClick={() => navigate(paths.login(route.path))}>
            <img src={userIcon} width={20} height={20} alt="" />
            <span>로그인</span>
          </button>
        )}
      </div>
    </header>
  )
}

function SunIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" aria-hidden>
      <circle cx="12" cy="12" r="4.2" />
      <path d="M12 2.5v2.2M12 19.3v2.2M4.6 4.6l1.6 1.6M17.8 17.8l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6" />
    </svg>
  )
}

function MoonIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" aria-hidden>
      <path d="M20 14.6A8.2 8.2 0 0 1 9.4 4a8.2 8.2 0 1 0 10.6 10.6Z" />
    </svg>
  )
}
