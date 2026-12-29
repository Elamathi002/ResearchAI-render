import {
  ArrowRight,
  BookMarked,
  FileText,
  FolderPlus,
  MessageSquare,
  Search,
  Sparkles,
  Upload,
} from 'lucide-react'
import ChartCard from './ChartCard'

export default function DashboardView({ data, loading, user, onNavigate }) {
  const stats = data?.statistics || {
    total_papers_uploaded: 0,
    papers_analyzed: 0,
    saved_research_papers: 0,
    ai_conversations: 0,
    reports_generated: 0,
  }

  const charts = data?.charts || {}
  const usage = data?.usage || { current: {}, limits: {} }

  const activityLabels = (charts.research_activity || []).map((x) => x.date)
  const activityValues = (charts.research_activity || []).map((x) => x.count)
  const yearLabels = (charts.papers_by_year || []).map((x) => x.year)
  const yearValues = (charts.papers_by_year || []).map((x) => x.count)
  const topicLabels = (charts.research_topics || []).map((x) => x.topic)
  const topicValues = (charts.research_topics || []).map((x) => x.count)
  const statusLabels = (charts.document_status || []).map((x) => x.status)
  const statusValues = (charts.document_status || []).map((x) => x.count)

  return (
    <div className="page-stack">
      <section className="welcome-card">
        <div>
          <p className="eyebrow">Academic Command Center</p>
          <h2>Welcome back, Researcher!</h2>
          <p>
            Signed in as <strong>{user?.full_name}</strong>
            {user?.institution ? ` · ${user.institution}` : ''}.
            {data && !data.ai_configured
              ? ' Configure LLAMA_BASE_URL in .env to enable Llama AI synthesis.'
              : ' Grounded OpenAlex discovery and ChromaDB RAG indexing are ready.'}
          </p>
          <div className="welcome-actions">
            <button className="btn-primary" type="button" onClick={() => onNavigate('Discover Papers')}>
              <Search size={15} /> Discover Papers
            </button>
            <button className="btn-secondary" type="button" onClick={() => onNavigate('Upload Papers')}>
              <Upload size={15} /> Upload PDF
            </button>
          </div>
        </div>
        <div className="orb" aria-hidden="true">
          <span className="orb-core" />
          <span className="orb-ring ring-one" />
          <span className="orb-ring ring-two" />
        </div>
      </section>

      <section className="stats-grid" aria-label="Workspace statistics">
        {[
          ['Total Papers Uploaded', stats.total_papers_uploaded, FileText],
          ['Papers Analyzed', stats.papers_analyzed, Sparkles],
          ['Saved Research Papers', stats.saved_research_papers, BookMarked],
          ['AI Conversations', stats.ai_conversations, MessageSquare],
          ['Reports Generated', stats.reports_generated, FolderPlus],
        ].map(([label, val, Icon]) => (
          <div className="stat-card" key={label}>
            <div className="stat-top">
              <span>{label}</span>
              <Icon size={16} />
            </div>
            <strong>{loading ? '—' : val}</strong>
          </div>
        ))}
      </section>

      <section className="quick-grid" aria-label="Quick access tools">
        {[
          ['Discover papers', 'Search OpenAlex, Crossref, arXiv & PubMed', 'Discover Papers'],
          ['Upload PDF', 'Extract sections and build RAG index', 'Upload Papers'],
          ['Compare studies', 'Analyze methods, datasets and results', 'Paper Comparison'],
          ['Detect gaps', 'Surface limitations & candidate gaps', 'Research Gap Detection'],
        ].map(([title, desc, target]) => (
          <button className="action-card" type="button" key={title} onClick={() => onNavigate(target)}>
            <span className="action-icon"><Sparkles size={17} /></span>
            <span>
              <strong>{title}</strong>
              <small>{desc}</small>
            </span>
            <ArrowRight size={15} className="arrow" />
          </button>
        ))}
      </section>

      <section className="charts-grid">
        <ChartCard
          title="Research Activity"
          subtitle="Timeline"
          type="line"
          labels={activityLabels}
          datasets={[
            {
              label: 'Actions',
              data: activityValues,
              borderColor: '#5b8def',
              backgroundColor: 'rgba(91,141,239,0.18)',
              fill: true,
              tension: 0.3,
            },
          ]}
          emptyMessage="Run searches, uploads, or AI analyses to track daily activity."
        />
        <ChartCard
          title="Papers by Publication Year"
          subtitle="Corpus"
          type="bar"
          labels={yearLabels}
          datasets={[
            {
              label: 'Papers',
              data: yearValues,
              backgroundColor: '#7358d8',
              borderRadius: 6,
            },
          ]}
          emptyMessage="Save or upload papers with publication years to see distribution."
        />
        <ChartCard
          title="Research Topics"
          subtitle="Themes"
          type="bar"
          labels={topicLabels}
          datasets={[
            {
              label: 'Mentions',
              data: topicValues,
              backgroundColor: '#38bdf8',
              borderRadius: 6,
            },
          ]}
          emptyMessage="Topics appear as you save OpenAlex papers or upload tagged PDFs."
        />
        <ChartCard
          title="Document Analysis Status"
          subtitle="Processing"
          type="doughnut"
          labels={statusLabels}
          datasets={[
            {
              data: statusValues,
              backgroundColor: ['#45d6a0', '#f59e0b', '#ef7183'],
            },
          ]}
          emptyMessage="Upload a PDF to view extraction and indexing status."
        />
      </section>

      <section className="overview-grid">
        <div className="panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Recent Activity</p>
              <h3>Latest Research Events</h3>
            </div>
            <button className="btn-ghost-sm" type="button" onClick={() => onNavigate('Research History')}>
              View all
            </button>
          </div>
          <div className="list-body">
            {(data?.recent_activity || []).length === 0 ? (
              <div className="empty-state compact">
                <p>No research activity recorded yet.</p>
              </div>
            ) : (
              data.recent_activity.map((item) => (
                <div className="list-row" key={item.id}>
                  <div>
                    <strong>{item.title}</strong>
                    <small>{item.action_type.replace(/_/g, ' ')}</small>
                  </div>
                  <span className="muted-date">{new Date(item.created_at).toLocaleDateString()}</span>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Monthly Quotas</p>
              <h3>{usage.plan_name || 'Free'} Plan Usage</h3>
            </div>
            <button className="btn-ghost-sm" type="button" onClick={() => onNavigate('Subscription')}>
              Manage
            </button>
          </div>
          <div className="list-body">
            {[
              ['PDF Uploads', usage.current?.uploads || 0, usage.limits?.uploads_per_month || 5],
              ['AI Questions', usage.current?.ai_questions || 0, usage.limits?.ai_questions_per_month || 25],
              ['Reports', usage.current?.reports || 0, usage.limits?.reports_per_month || 2],
            ].map(([label, used, max]) => (
              <div className="quota-row" key={label}>
                <div className="quota-head">
                  <span>{label}</span>
                  <strong>{used} / {max}</strong>
                </div>
                <div className="quota-bar">
                  <div style={{ width: `${Math.min(100, (used / Math.max(1, max)) * 100)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="overview-grid equal">
        <div className="panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Uploads</p>
              <h3>Recently Uploaded PDFs</h3>
            </div>
            <button className="btn-ghost-sm" type="button" onClick={() => onNavigate('My Library')}>
              Library
            </button>
          </div>
          <div className="list-body">
            {(data?.recent_documents || []).length === 0 ? (
              <div className="empty-state compact"><p>No PDFs uploaded yet.</p></div>
            ) : (
              data.recent_documents.map((doc) => (
                <div className="list-row" key={doc.id}>
                  <div>
                    <strong>{doc.title}</strong>
                    <small>{doc.page_count} pages · {doc.folder}</small>
                  </div>
                  <span className={`badge ${doc.status}`}>{doc.status}</span>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Saved &amp; Chats</p>
              <h3>Recent AI Conversations</h3>
            </div>
            <button className="btn-ghost-sm" type="button" onClick={() => onNavigate('AI Research Chat')}>
              Open Chat
            </button>
          </div>
          <div className="list-body">
            {(data?.recent_conversations || []).length === 0 ? (
              <div className="empty-state compact"><p>No conversations started yet.</p></div>
            ) : (
              data.recent_conversations.map((conv) => (
                <div className="list-row" key={conv.id}>
                  <div>
                    <strong>{conv.title}</strong>
                    <small>{conv.mode} · {conv.message_count} messages</small>
                  </div>
                  <span className="muted-date">{new Date(conv.updated_at).toLocaleDateString()}</span>
                </div>
              ))
            )}
          </div>
        </div>
      </section>
    </div>
  )
}
