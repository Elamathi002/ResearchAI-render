import { useState } from 'react'
import { Download, Sparkles } from 'lucide-react'
import { apiRequest } from '../api/client'
import ChartCard from './ChartCard'

function formatValue(val) {
  if (val === null || val === undefined || val === '') return 'Not specified in document'
  if (Array.isArray(val)) return val.length ? val.join('; ') : 'Not specified in document'
  if (typeof val === 'object') return JSON.stringify(val, null, 2)
  return String(val)
}

export default function AnalysisViews({
  activeView,
  documents,
  preselectedDocId,
  onNavigateUpload,
}) {
  const [selectedDocId, setSelectedDocId] = useState(preselectedDocId || '')
  const [selectedMultiIds, setSelectedMultiIds] = useState([])
  const [summaryMode, setSummaryMode] = useState('detailed')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [summaryResult, setSummaryResult] = useState(null)
  const [extractResult, setExtractResult] = useState(null)
  const [compareResult, setCompareResult] = useState(null)
  const [similarityResult, setSimilarityResult] = useState(null)
  const [gapsResult, setGapsResult] = useState(null)

  const effectiveSelectedDocId =
    preselectedDocId || selectedDocId || (documents.length > 0 ? documents[0].id : '')

  function toggleMulti(id) {
    setSelectedMultiIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    )
  }

  async function runSummarize() {
    if (!effectiveSelectedDocId) return
    setLoading(true)
    setError('')
    try {
      const res = await apiRequest('/assistant/summarize', {
        method: 'POST',
        body: JSON.stringify({ document_id: effectiveSelectedDocId, mode: summaryMode }),
      })
      setSummaryResult(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function runExtract() {
    if (!effectiveSelectedDocId) return
    setLoading(true)
    setError('')
    try {
      const res = await apiRequest('/assistant/extract', {
        method: 'POST',
        body: JSON.stringify({ document_id: effectiveSelectedDocId }),
      })
      setExtractResult(res.extraction)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  function downloadExtractionCsv() {
    if (!extractResult) return
    const rows = Object.entries(extractResult).map(([k, v]) => [k, formatValue(v)])
    const csv = ['Field,Value', ...rows.map(([k, v]) => `"${k}","${v.replace(/"/g, '""')}"`)].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'researchai-extraction.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  async function runMultiAnalysis(endpoint, setter) {
    if (selectedMultiIds.length < 2) {
      setError('Select at least 2 uploaded PDFs to run this multi-paper analysis.')
      return
    }
    setLoading(true)
    setError('')
    try {
      const res = await apiRequest(`/assistant/${endpoint}`, {
        method: 'POST',
        body: JSON.stringify({ document_ids: selectedMultiIds }),
      })
      setter(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  if (documents.length === 0) {
    return (
      <div className="panel padded empty-state">
        <h4>Upload PDF papers first</h4>
        <p>This analysis workspace operates on PDFs you have uploaded to your private library.</p>
        <button className="btn-primary" type="button" onClick={onNavigateUpload}>
          Go to Upload Papers
        </button>
      </div>
    )
  }

  const isSingle = activeView === 'Paper Summarization' || activeView === 'Information Extraction'

  return (
    <div className="page-stack">
      <div className="panel padded">
        <div className="panel-head-inline">
          <div>
            <p className="eyebrow">AI Academic Analysis</p>
            <h3>{activeView}</h3>
          </div>
        </div>

        {isSingle ? (
          <div className="analysis-controls">
            <label>
              Target Document
              <select value={effectiveSelectedDocId} onChange={(e) => setSelectedDocId(e.target.value)}>
                {documents.map((doc) => (
                  <option key={doc.id} value={doc.id}>{doc.title}</option>
                ))}
              </select>
            </label>

            {activeView === 'Paper Summarization' && (
              <label>
                Summary Mode
                <select value={summaryMode} onChange={(e) => setSummaryMode(e.target.value)}>
                  <option value="short">Short</option>
                  <option value="detailed">Detailed</option>
                  <option value="beginner">Beginner-friendly</option>
                  <option value="technical">Technical</option>
                  <option value="section">Section-by-section</option>
                </select>
              </label>
            )}

            <button
              className="btn-primary"
              type="button"
              disabled={loading || !effectiveSelectedDocId}
              onClick={activeView === 'Paper Summarization' ? runSummarize : runExtract}
            >
              <Sparkles size={15} />
              {loading
                ? 'Analyzing...'
                : activeView === 'Paper Summarization'
                  ? 'Generate Summary'
                  : 'Extract Information'}
            </button>
          </div>
        ) : (
          <div className="multi-doc-picker">
            <p className="muted-copy">Select 2 or more uploaded documents:</p>
            <div className="multi-doc-grid">
              {documents.map((doc) => (
                <label key={doc.id} className="doc-check-card">
                  <input
                    type="checkbox"
                    checked={selectedMultiIds.includes(doc.id)}
                    onChange={() => toggleMulti(doc.id)}
                  />
                  <span>
                    <strong>{doc.title}</strong>
                    <small>{doc.page_count} pages</small>
                  </span>
                </label>
              ))}
            </div>
            <div className="row-actions">
              {activeView === 'Paper Comparison' && (
                <button
                  className="btn-primary"
                  type="button"
                  disabled={loading}
                  onClick={() => runMultiAnalysis('compare', (r) => setCompareResult(r.comparison))}
                >
                  {loading ? 'Comparing...' : 'Compare Selected Papers'}
                </button>
              )}
              {activeView === 'Similarity Analysis' && (
                <button
                  className="btn-primary"
                  type="button"
                  disabled={loading}
                  onClick={() => runMultiAnalysis('similarity', setSimilarityResult)}
                >
                  {loading ? 'Computing Similarity...' : 'Analyze Semantic Similarity'}
                </button>
              )}
              {activeView === 'Research Gap Detection' && (
                <button
                  className="btn-primary"
                  type="button"
                  disabled={loading}
                  onClick={() => runMultiAnalysis('research-gaps', (r) => setGapsResult(r.analysis))}
                >
                  {loading ? 'Detecting Gaps...' : 'Detect Research Gaps'}
                </button>
              )}
            </div>
          </div>
        )}

        {error && <p className="inline-error">{error}</p>}
      </div>

      {activeView === 'Paper Summarization' && summaryResult?.summary && (
        <div className="panel padded">
          <div className="panel-head-inline">
            <h3>Structured Summary ({summaryResult.mode})</h3>
          </div>
          <div className="kv-grid">
            {[
              ['Paper Title', 'paper_title'],
              ['Research Problem', 'research_problem'],
              ['Objectives', 'objectives'],
              ['Background', 'background'],
              ['Methodology', 'methodology'],
              ['Dataset', 'dataset'],
              ['Tools & Technologies', 'tools_and_technologies'],
              ['Algorithms', 'algorithms'],
              ['Findings', 'findings'],
              ['Results', 'results'],
              ['Limitations', 'limitations'],
              ['Future Scope', 'future_scope'],
              ['Conclusion', 'conclusion'],
              ['Missing Information', 'missing_information'],
            ].map(([label, key]) => (
              <div className="kv-card" key={key}>
                <span className="eyebrow">{label}</span>
                <p>{formatValue(summaryResult.summary[key])}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeView === 'Information Extraction' && extractResult && (
        <div className="panel padded">
          <div className="panel-head-inline">
            <h3>Extracted Study Matrix</h3>
            <button className="btn-secondary-sm" type="button" onClick={downloadExtractionCsv}>
              <Download size={14} /> Export CSV
            </button>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Dimension</th>
                  <th>Extracted Information</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(extractResult).map(([k, v]) => (
                  <tr key={k}>
                    <td><strong>{k.replace(/_/g, ' ')}</strong></td>
                    <td>{formatValue(v)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeView === 'Paper Comparison' && compareResult && (
        <div className="page-stack">
          <div className="panel padded">
            <h3>Comparative Synthesis</h3>
            <p>{compareResult.synthesis_summary}</p>
            <div className="kv-grid">
              <div className="kv-card">
                <span className="eyebrow">Similarities</span>
                <ul>{(compareResult.similarities || []).map((s, i) => <li key={i}>{s}</li>)}</ul>
              </div>
              <div className="kv-card">
                <span className="eyebrow">Methodological Differences</span>
                <ul>{(compareResult.methodological_differences || []).map((s, i) => <li key={i}>{s}</li>)}</ul>
              </div>
              <div className="kv-card">
                <span className="eyebrow">Conflicting Findings</span>
                <ul>{(compareResult.conflicting_findings || []).map((s, i) => <li key={i}>{s}</li>)}</ul>
              </div>
            </div>
          </div>

          {(compareResult.papers || []).length > 0 && (
            <div className="panel padded table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Paper</th>
                    <th>Problem</th>
                    <th>Methodology</th>
                    <th>Dataset</th>
                    <th>Algorithms</th>
                    <th>Results &amp; Metrics</th>
                    <th>Limitations</th>
                    <th>Pages</th>
                  </tr>
                </thead>
                <tbody>
                  {compareResult.papers.map((p, idx) => (
                    <tr key={p.document_id || idx}>
                      <td><strong>{p.title}</strong><br /><small>{formatValue(p.authors)} ({p.year || 'N/A'})</small></td>
                      <td>{formatValue(p.research_problem)}</td>
                      <td>{formatValue(p.methodology)}</td>
                      <td>{formatValue(p.dataset)}</td>
                      <td>{formatValue(p.algorithms)}</td>
                      <td>{formatValue(p.results)} / {formatValue(p.metrics)}</td>
                      <td>{formatValue(p.limitations)}</td>
                      <td>{formatValue(p.page_references)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {activeView === 'Similarity Analysis' && similarityResult && (
        <div className="page-stack">
          <div className="panel padded">
            <div className="panel-head-inline">
              <h3>Semantic Similarity Results</h3>
              <span className="pill-badge">{similarityResult.embedding_method}</span>
            </div>
            <p className="inline-notice">{similarityResult.measurement_explanation}</p>
            <div className="kv-grid">
              {(similarityResult.pairs || []).map((pair, i) => (
                <div className="kv-card" key={i}>
                  <span className="eyebrow">
                    {pair.document_a_title} ↔ {pair.document_b_title}
                  </span>
                  <strong className="big-score">{pair.overall_similarity_score}%</strong>
                  <small>
                    Abstract: {pair.dimension_scores?.abstract ?? 0}% · Method: {pair.dimension_scores?.methodology ?? 0}% ·
                    Results: {pair.dimension_scores?.results ?? 0}%
                  </small>
                </div>
              ))}
            </div>
          </div>

          <ChartCard
            title="Pairwise Semantic Similarity"
            subtitle="Embeddings"
            type="bar"
            allowDownload
            labels={(similarityResult.pairs || []).map(
              (p) => `${p.document_a_title.slice(0, 16)} vs ${p.document_b_title.slice(0, 16)}`,
            )}
            datasets={[
              {
                label: 'Similarity Score (0-100)',
                data: (similarityResult.pairs || []).map((p) => p.overall_similarity_score),
                backgroundColor: '#5b8def',
                borderRadius: 6,
              },
            ]}
          />
        </div>
      )}

      {activeView === 'Research Gap Detection' && gapsResult && (
        <div className="page-stack">
          <div className="panel padded">
            <h3>Research Gap &amp; Opportunity Analysis</h3>
            <p className="inline-warning">{gapsResult.hypotheses_disclaimer}</p>

            {(gapsResult.author_reported_limitations || []).length > 0 && (
              <div className="gap-section">
                <h4>Author-Reported Limitations</h4>
                <div className="kv-grid">
                  {gapsResult.author_reported_limitations.map((lim, i) => (
                    <div className="kv-card" key={i}>
                      <strong>{lim.title || lim.document_id}</strong>
                      <p>{lim.limitation}</p>
                      <small>Pages: {formatValue(lim.page_references)}</small>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {(gapsResult.potential_research_gaps || []).length > 0 && (
              <div className="gap-section">
                <h4>Candidate Research Gaps &amp; Hypotheses</h4>
                <div className="paper-results-list">
                  {gapsResult.potential_research_gaps.map((gap, i) => (
                    <div className="kv-card" key={i}>
                      <span className="tag">Hypothesis for Investigation</span>
                      <h4>{gap.gap_title}</h4>
                      <p><strong>Supporting evidence:</strong> {gap.supporting_evidence}</p>
                      <p><strong>Why it matters:</strong> {gap.why_it_matters}</p>
                      <p><strong>Suggested research questions:</strong> {formatValue(gap.hypothesis_research_questions)}</p>
                      <p><strong>Suggested objectives:</strong> {formatValue(gap.hypothesis_objectives)}</p>
                      <p><strong>Possible methodologies:</strong> {formatValue(gap.hypothesis_methodologies)}</p>
                      <small>Document refs: {formatValue(gap.document_ids)} · Pages: {formatValue(gap.page_references)}</small>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
