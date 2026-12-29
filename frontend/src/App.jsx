import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { Menu, Moon, Sun } from 'lucide-react'
import './App.css'
import { apiRequest, clearTokens, getStoredTokens } from './api/client'
import AuthModal from './components/AuthModal'
import BrandLogo from './components/BrandLogo'
import LandingPage from './components/LandingPage'
import Sidebar from './components/Sidebar'
const DashboardView = lazy(() => import('./components/DashboardView'))
const DiscoverPapersView = lazy(() => import('./components/DiscoverPapersView'))
const UploadPapersView = lazy(() => import('./components/UploadPapersView'))
const LibraryView = lazy(() => import('./components/LibraryView'))
const AssistantChatView = lazy(() => import('./components/AssistantChatView'))
const VoiceAssistantView = lazy(() => import('./components/VoiceAssistantView'))
const AnalysisViews = lazy(() => import('./components/AnalysisViews'))
const WorkspaceToolsViews = lazy(() =>
  import('./components/WorkspaceToolsViews').then((module) => ({
    default: function WorkspaceToolsAdapter(props) {
      const View = module[props.view]
      return <View {...props} />
    },
  })),
)
const AccountViews = lazy(() =>
  import('./components/AccountViews').then((module) => ({
    default: function AccountViewsAdapter(props) {
      const View = module[props.view]
      return <View {...props} />
    },
  })),
)

export default function App() {
  const [theme, setTheme] = useState(() => localStorage.getItem('researchai_theme') || 'light')
  const [backendStatus, setBackendStatus] = useState('Checking')
  const [user, setUser] = useState(null)
  const [authChecked, setAuthChecked] = useState(() => {
    const { accessToken, refreshToken } = getStoredTokens()
    return !accessToken && !refreshToken
  })
  const [authMode, setAuthMode] = useState(null)
  const [viewMode, setViewMode] = useState('landing')
  const [activeItem, setActiveItem] = useState('Dashboard')
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  const [dashboardData, setDashboardData] = useState(null)
  const [dashboardLoading, setDashboardLoading] = useState(false)
  const [documents, setDocuments] = useState([])
  const [preselectedDocId, setPreselectedDocId] = useState('')
  const [chatInitialPrompt, setChatInitialPrompt] = useState('')
  const [pendingVerifyToken, setPendingVerifyToken] = useState('')

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    localStorage.setItem('researchai_theme', theme)
  }, [theme])

  const loadWorkspaceData = useCallback(async () => {
    setDashboardLoading(true)
    try {
      const [dash, docs] = await Promise.all([
        apiRequest('/dashboard'),
        apiRequest('/documents'),
      ])
      setDashboardData(dash)
      setDocuments(docs.documents || [])
    } catch {
      // handled by auth state
    } finally {
      setDashboardLoading(false)
    }
  }, [])

  useEffect(() => {
    fetch('/api/v1/health')
      .then((res) => {
        if (!res.ok) throw new Error('API offline')
        return res.json()
      })
      .then(() => setBackendStatus('Connected'))
      .catch(() => setBackendStatus('Offline'))

    const { accessToken, refreshToken } = getStoredTokens()
    if (!accessToken && !refreshToken) {
      return
    }
    apiRequest('/auth/me')
      .then((profile) => {
        setUser(profile)
        setViewMode('workspace')
        apiRequest('/dashboard').then(setDashboardData).catch(() => {})
        apiRequest('/documents').then((d) => setDocuments(d.documents || [])).catch(() => {})
      })
      .catch(() => {
        clearTokens()
      })
      .finally(() => setAuthChecked(true))
  }, [])

  function handleAuthSuccess(loggedInUser, devVerificationToken = '') {
    setUser(loggedInUser)
    setAuthMode(null)
    setViewMode('workspace')
    setActiveItem('Dashboard')
    if (devVerificationToken) setPendingVerifyToken(devVerificationToken)
    loadWorkspaceData()
  }

  async function handleLogout() {
    const { refreshToken } = getStoredTokens()
    try {
      await apiRequest('/auth/logout', {
        method: 'POST',
        body: JSON.stringify({ refresh_token: refreshToken || null }),
      })
    } catch {
      // proceed with client sign out
    }
    clearTokens()
    setUser(null)
    setDashboardData(null)
    setDocuments([])
    setViewMode('landing')
  }

  async function handleVerifyNow() {
    if (!pendingVerifyToken) return
    try {
      await apiRequest('/auth/verify-email', {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({ token: pendingVerifyToken }),
      })
      setPendingVerifyToken('')
      const updated = await apiRequest('/auth/me')
      setUser(updated)
    } catch {
      // ignore
    }
  }

  function navigateToAnalysis(docId, targetView) {
    setPreselectedDocId(docId)
    setActiveItem(targetView)
  }

  function navigateToChatWithPrompt(prompt) {
    setChatInitialPrompt(prompt)
    setActiveItem('AI Research Chat')
  }

  function toggleTheme() {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))
  }

  if (!authChecked) {
    return (
      <div className="boot-screen">
        <BrandLogo size="lg" showText={false} />
        <p>Loading ResearchAI...</p>
      </div>
    )
  }

  const showLanding = !user || viewMode === 'landing'

  return (
    <>
      {showLanding ? (
        <LandingPage
          theme={theme}
          onToggleTheme={toggleTheme}
          onOpenAuth={(mode) => setAuthMode(mode)}
          isAuthenticated={Boolean(user)}
          onEnterWorkspace={() => {
            setViewMode('workspace')
            loadWorkspaceData()
          }}
        />
      ) : (
        <div className="app-shell">
          <Sidebar
            activeItem={activeItem}
            onSelect={(item) => {
              setActiveItem(item)
              if (item === 'Dashboard' || item === 'Research Visualization') {
                loadWorkspaceData()
              }
            }}
            user={user}
            onLogout={handleLogout}
            onBackToLanding={() => setViewMode('landing')}
            mobileOpen={mobileMenuOpen}
            onCloseMobile={() => setMobileMenuOpen(false)}
          />

          <main className="main-content">
            <header className="topbar">
              <div className="topbar-left">
                <button
                  className="icon-button mobile-menu-btn"
                  type="button"
                  aria-label="Open navigation menu"
                  onClick={() => setMobileMenuOpen(true)}
                >
                  <Menu size={17} />
                </button>
                <div>
                  <p className="eyebrow">ResearchAI Workspace</p>
                  <h1>{activeItem}</h1>
                </div>
              </div>

              <div className="header-actions">
                <span className={`status ${backendStatus.toLowerCase()}`}>
                  <i /> {backendStatus}
                </span>
                <button
                  className="icon-button"
                  type="button"
                  onClick={toggleTheme}
                  aria-label="Toggle theme"
                  title="Toggle light/dark mode"
                >
                  {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
                </button>
                <button className="account-button" type="button" onClick={() => setActiveItem('Settings')}>
                  <span className="account-avatar">
                    {(user?.full_name || 'R').slice(0, 2).toUpperCase()}
                  </span>
                  <span>{user?.full_name}</span>
                </button>
              </div>
            </header>

            {pendingVerifyToken && !user?.is_verified && (
              <div className="verify-banner">
                <span>Your account email is unverified in development mode.</span>
                <button className="btn-primary-sm" type="button" onClick={handleVerifyNow}>
                  Verify Email Now
                </button>
              </div>
            )}

            <Suspense fallback={<div className="page-loading">Loading view...</div>}>
            {activeItem === 'Dashboard' && (
              <DashboardView
                data={dashboardData}
                loading={dashboardLoading}
                user={user}
                onNavigate={(item) => setActiveItem(item)}
              />
            )}

            {activeItem === 'Discover Papers' && (
              <DiscoverPapersView
                onAnalyzeTopic={navigateToChatWithPrompt}
                onLibraryChanged={loadWorkspaceData}
              />
            )}

            {activeItem === 'Upload Papers' && (
              <UploadPapersView
                documents={documents}
                onRefreshDocuments={loadWorkspaceData}
                onSelectForAnalysis={navigateToAnalysis}
              />
            )}

            {activeItem === 'My Library' && (
              <LibraryView
                onRefreshDocuments={loadWorkspaceData}
                onAnalyzeDocument={navigateToAnalysis}
              />
            )}

            {activeItem === 'AI Research Chat' && (
              <AssistantChatView
                key={chatInitialPrompt ? `chat-${chatInitialPrompt}` : 'chat'}
                documents={documents}
                initialPrompt={chatInitialPrompt}
              />
            )}

            {activeItem === 'Voice Assistant' && <VoiceAssistantView />}

            {[
              'Paper Summarization',
              'Information Extraction',
              'Paper Comparison',
              'Similarity Analysis',
              'Research Gap Detection',
            ].includes(activeItem) && (
              <AnalysisViews
                activeView={activeItem}
                documents={documents}
                preselectedDocId={preselectedDocId}
                onNavigateUpload={() => setActiveItem('Upload Papers')}
              />
            )}

            {activeItem === 'Research Visualization' && (
              <WorkspaceToolsViews view="VisualizationView" dashboardData={dashboardData} />
            )}

            {activeItem === 'Report Generation' && <WorkspaceToolsViews view="ReportsView" documents={documents} />}

            {activeItem === 'Research Templates' && <WorkspaceToolsViews view="TemplatesView" />}

            {activeItem === 'Research History' && <WorkspaceToolsViews view="HistoryView" />}

            {activeItem === 'Subscription' && <AccountViews view="SubscriptionView" />}

            {activeItem === 'Settings' && (
              <AccountViews
                view="SettingsView"
                user={user}
                onUserUpdated={setUser}
                theme={theme}
                onToggleTheme={toggleTheme}
              />
            )}

            {activeItem === 'Help and Support' && <AccountViews view="HelpSupportView" />}
            </Suspense>
          </main>
        </div>
      )}

      {authMode && (
        <AuthModal
          mode={authMode}
          onChangeMode={setAuthMode}
          onClose={() => setAuthMode(null)}
          onAuthSuccess={handleAuthSuccess}
        />
      )}
    </>
  )
}
