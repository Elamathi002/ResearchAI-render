import {
  BarChart3,
  BookMarked,
  CreditCard,
  FilePlus2,
  FileSearch,
  FileSpreadsheet,
  FileText,
  GitCompare,
  HelpCircle,
  History,
  LayoutDashboard,
  LayoutTemplate,
  LogOut,
  MessageSquare,
  Mic,
  Search,
  Settings,
  Sparkles,
  Upload,
} from 'lucide-react'
import BrandLogo from './BrandLogo'

const SIDEBAR_ITEMS = [
  { id: 'Dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'Discover Papers', label: 'Discover Papers', icon: Search },
  { id: 'My Library', label: 'My Library', icon: BookMarked },
  { id: 'Upload Papers', label: 'Upload Papers', icon: Upload },
  { id: 'AI Research Chat', label: 'AI Research Chat', icon: MessageSquare },
  { id: 'Voice Assistant', label: 'Voice Assistant', icon: Mic },
  { id: 'Paper Summarization', label: 'Paper Summarization', icon: FileText },
  { id: 'Information Extraction', label: 'Information Extraction', icon: FileSpreadsheet },
  { id: 'Paper Comparison', label: 'Paper Comparison', icon: GitCompare },
  { id: 'Similarity Analysis', label: 'Similarity Analysis', icon: FileSearch },
  { id: 'Research Gap Detection', label: 'Research Gap Detection', icon: Sparkles },
  { id: 'Research Visualization', label: 'Research Visualization', icon: BarChart3 },
  { id: 'Report Generation', label: 'Report Generation', icon: FilePlus2 },
  { id: 'Research Templates', label: 'Research Templates', icon: LayoutTemplate },
  { id: 'Research History', label: 'Research History', icon: History },
  { id: 'Subscription', label: 'Subscription', icon: CreditCard },
  { id: 'Settings', label: 'Settings', icon: Settings },
  { id: 'Help and Support', label: 'Help and Support', icon: HelpCircle },
]

export default function Sidebar({
  activeItem,
  onSelect,
  user,
  onLogout,
  onBackToLanding,
  mobileOpen,
  onCloseMobile,
}) {
  const initials = (user?.full_name || 'R')
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() || '')
    .join('')

  return (
    <>
      {mobileOpen && <div className="sidebar-scrim" onClick={onCloseMobile} />}
      <aside className={`sidebar ${mobileOpen ? 'open' : ''}`}>
        <button className="brand" type="button" onClick={onBackToLanding}>
          <BrandLogo size="sm" showText />
        </button>

        <nav className="navigation" aria-label="Primary navigation">
          {SIDEBAR_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              className={activeItem === id ? 'nav-item active' : 'nav-item'}
              onClick={() => {
                onSelect(id)
                onCloseMobile()
              }}
            >
              <span className="nav-icon" aria-hidden="true">
                <Icon size={16} />
              </span>
              <span>{label}</span>
            </button>
          ))}
          <button
            type="button"
            className="nav-item logout-item"
            onClick={() => {
              onCloseMobile()
              onLogout()
            }}
          >
            <span className="nav-icon" aria-hidden="true">
              <LogOut size={16} />
            </span>
            <span>Logout</span>
          </button>
        </nav>

        <div className="sidebar-footer">
          <button
            className="profile"
            type="button"
            onClick={() => {
              onSelect('Settings')
              onCloseMobile()
            }}
          >
            <span className="avatar">{initials || 'R'}</span>
            <span>
              <strong>{user?.full_name || 'Researcher'}</strong>
              <small>{(user?.plan || 'free').toUpperCase()} plan</small>
            </span>
          </button>
        </div>
      </aside>
    </>
  )
}
