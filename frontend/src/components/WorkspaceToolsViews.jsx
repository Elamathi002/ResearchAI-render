import { useCallback, useEffect, useState } from 'react'
import { Download, FilePlus2, Trash2 } from 'lucide-react'
import { apiRequest, downloadAuthenticatedFile } from '../api/client'
import ChartCard from './ChartCard'

export function VisualizationView({ dashboardData }) {
  const charts = dashboardData?.charts || {}
  return (
    <div className="page-stack">
      <div className="panel padded">
        <p className="eyebrow">Analytics</p>
        <h3>Interactive Research Visualizations</h3>
        <p className="muted-copy">
          All charts reflect actual papers, uploads, topics, and analysis records in your ResearchAI database. Download any chart as a PNG image.
        </p>
      </div>
      <div className="charts-grid">
        <ChartCard
          title="Research Activity Over Time"
          subtitle="History"
          type="line"
          allowDownload
          labels={(charts.research_activity || []).map((x) => x.date)}
          datasets={[
            {
              label: 'Research Events',
              data: (charts.research_activity || []).map((x) => x.count),
              borderColor: '#5b8def',
              backgroundColor: 'rgba(91,141,239,0.2)',
              fill: true,
            },
          ]}
        />
        <ChartCard
          title="Publication Year Distribution"
          subtitle="Papers"
          type="bar"
          allowDownload
          labels={(charts.papers_by_year || []).map((x) => x.year)}
          datasets={[
            {
              label: 'Papers',
              data: (charts.papers_by_year || []).map((x) => x.count),
              backgroundColor: '#7358d8',
              borderRadius: 6,
            },
          ]}
        />
        <ChartCard
          title="Top Research Topics"
          subtitle="Corpus"
          type="bar"
          allowDownload
          labels={(charts.research_topics || []).map((x) => x.topic)}
          datasets={[
            {
              label: 'Frequency',
              data: (charts.research_topics || []).map((x) => x.count),
              backgroundColor: '#38bdf8',
              borderRadius: 6,
            },
          ]}
        />
        <ChartCard
          title="Document Processing Status"
          subtitle="Pipeline"
          type="doughnut"
          allowDownload
          labels={(charts.document_status || []).map((x) => x.status)}
          datasets={[
            {
              data: (charts.document_status || []).map((x) => x.count),
              backgroundColor: ['#45d6a0', '#f59e0b', '#ef7183'],
            },
          ]}
        />
      </div>
    </div>
  )
}

export function ReportsView({ documents }) {
  const [reports, setReports] = useState([])
  const [title, setTitle] = useState('')
  const [topic, setTopic] = useState('')
  const [format, setFormat] = useState('pdf')
  const [selectedDocs, setSelectedDocs] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const loadReports = useCallback(async () => {
    try {
      const data = await apiRequest('/reports')
      setReports(data.reports || [])
    } catch {
      // ignore
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadInitialReports() {
      try {
        const data = await apiRequest('/reports')
        if (!cancelled) setReports(data.reports || [])
      } catch {
        // Ignore initial report-list failures.
      }
    }
    void loadInitialReports()
    return () => {
      cancelled = true
    }
  }, [])

  async function handleGenerate(event) {
    event.preventDefault()
    if (!title.trim() || !topic.trim()) return
    setLoading(true)
    setError('')
    try {
      await apiRequest('/reports/generate', {
        method: 'POST',
        body: JSON.stringify({
          title: title.trim(),
          topic: topic.trim(),
          format,
          document_ids: selectedDocs,
        }),
      })
      setTitle('')
      setTopic('')
      await loadReports()
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function handleDelete(id) {
    try {
      await apiRequest(`/reports/${id}`, { method: 'DELETE' })
      await loadReports()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="page-stack">
      <form className="panel padded" onSubmit={handleGenerate}>
        <p className="eyebrow">Academic Export</p>
        <h3>Generate Structured Research Report</h3>
        <div className="upload-meta-grid">
          <label>
            Report Title
            <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Literature Synthesis on LLM Agents" required />
          </label>
          <label>
            Research Topic
            <input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="Retrieval-Augmented Generation" required />
          </label>
          <label>
            Export Format
            <select value={format} onChange={(e) => setFormat(e.target.value)}>
              <option value="pdf">PDF (.pdf)</option>
              <option value="docx">Word Document (.docx)</option>
              <option value="csv">Metadata Table (.csv)</option>
              <option value="xlsx">Excel Workbook (.xlsx)</option>
            </select>
          </label>
        </div>

        {documents.length > 0 && (
          <div className="multi-doc-picker">
            <p className="muted-copy">Attach documents to ground report findings and references:</p>
            <div className="multi-doc-grid">
              {documents.map((doc) => (
                <label className="doc-check-card" key={doc.id}>
                  <input
                    type="checkbox"
                    checked={selectedDocs.includes(doc.id)}
                    onChange={() =>
                      setSelectedDocs((prev) =>
                        prev.includes(doc.id) ? prev.filter((x) => x !== doc.id) : [...prev, doc.id],
                      )
                    }
                  />
                  <span><strong>{doc.title}</strong></span>
                </label>
              ))}
            </div>
          </div>
        )}

        {error && <p className="inline-error">{error}</p>}
        <button className="btn-primary" type="submit" disabled={loading}>
          <FilePlus2 size={15} /> {loading ? 'Generating Report...' : 'Generate & Save Report'}
        </button>
      </form>

      <div className="panel padded">
        <h3>Generated Reports ({reports.length})</h3>
        {reports.length === 0 ? (
          <div className="empty-state compact"><p>No reports generated yet.</p></div>
        ) : (
          <div className="list-body">
            {reports.map((rep) => (
              <div className="doc-row" key={rep.id}>
                <div>
                  <strong>{rep.title}</strong>
                  <small>{rep.topic} · {rep.format.toUpperCase()} · {new Date(rep.created_at).toLocaleString()}</small>
                </div>
                <div className="row-actions">
                  <button
                    className="btn-secondary-sm"
                    type="button"
                    onClick={() =>
                      downloadAuthenticatedFile(`/reports/${rep.id}/download`, `${rep.title}.${rep.format}`)
                    }
                  >
                    <Download size={14} /> Download {rep.format.toUpperCase()}
                  </button>
                  <button className="btn-ghost-sm danger" type="button" onClick={() => handleDelete(rep.id)}>
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

export function TemplatesView() {
  const [templates, setTemplates] = useState([])
  const [userTemplates, setUserTemplates] = useState([])
  const [activeTemplate, setActiveTemplate] = useState(null)
  const [draftTitle, setDraftTitle] = useState('')
  const [sections, setSections] = useState([])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const loadTemplates = useCallback(async () => {
    try {
      const data = await apiRequest('/templates')
      setTemplates(data.templates || [])
      setUserTemplates(data.user_templates || [])
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadInitialTemplates() {
      try {
        const data = await apiRequest('/templates')
        if (!cancelled) {
          setTemplates(data.templates || [])
          setUserTemplates(data.user_templates || [])
        }
      } catch (err) {
        if (!cancelled) setError(err.message)
      }
    }
    void loadInitialTemplates()
    return () => {
      cancelled = true
    }
  }, [])

  function selectTemplate(tpl) {
    setActiveTemplate(tpl)
    setDraftTitle(`${tpl.name} Draft`)
    setSections((tpl.structure?.sections || []).map((s) => ({ ...s })))
    setNotice('')
  }

  async function saveDraft() {
    if (!draftTitle.trim()) return
    try {
      await apiRequest('/templates/user', {
        method: 'POST',
        body: JSON.stringify({
          template_id: activeTemplate?.id || null,
          title: draftTitle.trim(),
          sections,
        }),
      })
      setNotice('Template draft saved to your workspace.')
      await loadTemplates()
    } catch (err) {
      setError(err.message)
    }
  }

  function exportDraftMarkdown() {
    const md = `# ${draftTitle}\n\n` + sections.map((s) => `## ${s.heading}\n\n${s.content || ''}`).join('\n\n')
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${draftTitle.toLowerCase().replace(/[^a-z0-9]+/g, '-')}.md`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="overview-grid equal">
      <div className="panel padded">
        <p className="eyebrow">14 Academic Structures</p>
        <h3>Research Templates</h3>
        <div className="template-list">
          {templates.map((tpl) => (
            <button
              key={tpl.id}
              type="button"
              className={`template-card ${activeTemplate?.id === tpl.id ? 'active' : ''}`}
              onClick={() => selectTemplate(tpl)}
            >
              <span className="tag">{tpl.category}</span>
              <strong>{tpl.name}</strong>
              <small>{tpl.description}</small>
            </button>
          ))}
        </div>
        {userTemplates.length > 0 && (
          <div className="saved-drafts-box">
            <h4>Saved Drafts ({userTemplates.length})</h4>
            {userTemplates.map((ut) => (
              <div className="list-row" key={ut.id}>
                <button
                  type="button"
                  className="text-link"
                  onClick={() => {
                    setActiveTemplate(null)
                    setDraftTitle(ut.title)
                    setSections(ut.content?.sections || [])
                  }}
                >
                  {ut.title}
                </button>
                <button
                  type="button"
                  className="btn-ghost-xs danger"
                  onClick={async () => {
                    await apiRequest(`/templates/user/${ut.id}`, { method: 'DELETE' })
                    await loadTemplates()
                  }}
                >
                  Delete
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="panel padded">
        <div className="panel-head-inline">
          <h3>{draftTitle || 'Select a template'}</h3>
          {sections.length > 0 && (
            <div className="row-actions">
              <button className="btn-secondary-sm" type="button" onClick={exportDraftMarkdown}>Export MD</button>
              <button className="btn-primary-sm" type="button" onClick={saveDraft}>Save Draft</button>
            </div>
          )}
        </div>
        {error && <p className="inline-error">{error}</p>}
        {notice && <p className="auth-notice">{notice}</p>}
        {sections.length === 0 ? (
          <div className="empty-state compact"><p>Choose a template on the left to edit, save, and export your outline.</p></div>
        ) : (
          <div className="template-editor">
            <label>
              Draft Title
              <input value={draftTitle} onChange={(e) => setDraftTitle(e.target.value)} />
            </label>
            {sections.map((sec, idx) => (
              <label key={idx}>
                {sec.heading}
                <textarea
                  rows={3}
                  value={sec.content || ''}
                  placeholder={`Write notes for ${sec.heading}...`}
                  onChange={(e) => {
                    const next = [...sections]
                    next[idx] = { ...next[idx], content: e.target.value }
                    setSections(next)
                  }}
                />
              </label>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

export function HistoryView() {
  const [items, setItems] = useState([])
  const [q, setQ] = useState('')
  const [actionType, setActionType] = useState('')
  const [selected, setSelected] = useState(null)

  const loadHistory = useCallback(async () => {
    const params = new URLSearchParams()
    if (q.trim()) params.set('q', q.trim())
    if (actionType) params.set('action_type', actionType)
    const data = await apiRequest(`/history?${params.toString()}`)
    setItems(data.items || [])
  }, [q, actionType])

  useEffect(() => {
    let cancelled = false
    async function loadInitialHistory() {
      try {
        const data = await apiRequest('/history')
        if (!cancelled) setItems(data.items || [])
      } catch {
        // Ignore initial history-list failures.
      }
    }
    void loadInitialHistory()
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="overview-grid equal">
      <div className="panel padded">
        <div className="panel-head-inline">
          <h3>Research History ({items.length})</h3>
          {items.length > 0 && (
            <button
              className="btn-ghost-sm danger"
              type="button"
              onClick={async () => {
                await apiRequest('/history', { method: 'DELETE' })
                setSelected(null)
                await loadHistory()
              }}
            >
              Clear all
            </button>
          )}
        </div>
        <div className="filter-row-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search history..." />
          <select value={actionType} onChange={(e) => setActionType(e.target.value)}>
            <option value="">All activity types</option>
            <option value="paper_search">Paper Searches</option>
            <option value="document_upload">PDF Uploads</option>
            <option value="assistant_chat">AI Chat</option>
            <option value="assistant_voice">Voice Assistant</option>
            <option value="summarization">Summarization</option>
            <option value="extraction">Extraction</option>
            <option value="comparison">Comparison</option>
            <option value="similarity">Similarity</option>
            <option value="research_gaps">Research Gaps</option>
            <option value="report_generated">Reports</option>
            <option value="template_used">Templates</option>
          </select>
        </div>

        <div className="list-body">
          {items.length === 0 ? (
            <div className="empty-state compact"><p>No matching history entries.</p></div>
          ) : (
            items.map((item) => (
              <div className="doc-row" key={item.id}>
                <button type="button" className="conv-select" onClick={() => setSelected(item)}>
                  <strong>{item.title}</strong>
                  <small>{item.action_type} · {new Date(item.created_at).toLocaleString()}</small>
                </button>
                <button
                  type="button"
                  className="btn-ghost-xs danger"
                  onClick={async () => {
                    await apiRequest(`/history/${item.id}`, { method: 'DELETE' })
                    if (selected?.id === item.id) setSelected(null)
                    await loadHistory()
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="panel padded">
        <h3>Entry Details</h3>
        {selected ? (
          <div className="doc-detail-box">
            <p><strong>Action:</strong> {selected.action_type}</p>
            <p><strong>Title:</strong> {selected.title}</p>
            {selected.query_or_target && <p><strong>Query / Target:</strong> {selected.query_or_target}</p>}
            <pre>{JSON.stringify(selected.result, null, 2)}</pre>
          </div>
        ) : (
          <div className="empty-state compact"><p>Select a history record to inspect saved details.</p></div>
        )}
      </div>
    </div>
  )
}
