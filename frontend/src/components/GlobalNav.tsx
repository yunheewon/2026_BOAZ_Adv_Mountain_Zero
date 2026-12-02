import logo from '../assets/figma/icons/logo.svg'
import userIcon from '../assets/figma/icons/nav-user.svg'
import { navigate, paths, useRoute } from '../router'
import { useAppState } from '../state/AppState'
import { Menu } from './Menu'
import { Caret } from './Caret'
import './components.css'

/** Figma "Component / Global Navigation" — 64px 공통 상단 메뉴 */
export function GlobalNav({ active, flat = false }: { active?: 'home' | 'workspaces'; flat?: boolean }) {
  const { user, signOut } = useAppState()
  const route = useRoute()

  return (
    <header className={`fs-topbar ${flat ? 'fs-topbar--flat' : ''}`}>
      <a className="fs-topbar__brand" href="#/" aria-label="FORKSIGHT 홈">
        <img src={logo} width={32} height={32} alt="" />
        <span>FORKSIGHT</span>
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
          <span>작업장 목록</span>
        </a>
      </nav>
      <div className="fs-topbar__right">
        <Menu
          align="right"
          items={user ? [{ value: 'logout', label: '로그아웃' }] : [{ value: 'login', label: '로그인' }]}
          onSelect={(v) => {
            if (v === 'logout') {
              signOut()
              navigate(paths.home)
            } else {
              navigate(paths.login(route.path))
            }
          }}
          footer={<span className="fs-menu__note">{user ? `${user.name} 계정으로 로그인됨` : '로그인하지 않음'}</span>}
          trigger={({ toggle, open }) => (
            <button className="fs-topbar__util fs-topbar__user" onClick={toggle} aria-expanded={open}>
              <img src={userIcon} width={20} height={20} alt="" />
              <span>{user?.name ?? '운영자'}</span>
              <span className="fs-topbar__caret">
                <Caret size={14} />
              </span>
            </button>
          )}
        />
      </div>
    </header>
  )
}
