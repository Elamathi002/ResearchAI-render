import { useState } from 'react'
import { Bookmark, ExternalLink, FileText, Search, Sparkles } from 'lucide-react'
import { apiRequest } from '../api/client'

export default function DiscoverPapersView({ onAnalyzeTopic, onLibraryChanged }) {
  const [query, setQuery] = useState('')
  const [source, setSource] = useState('openalex')
  const [year, setYear] = useState('')
  const [author, setAuthor] = useState('')
  const [doi, setDoi] = useState('')
  const [venue, setVenue] = useState('')
  const [domain, setDomain] = useState('')
  const [papers, setPapers] = useState([])
  const [providersUsed, setProvidersUsed] = useState([])
  const [warnings, setWarnings] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [savedIds, setSavedIds] = useState({})
  const [expandedPaper, setExpandedPaper] = useState(null)

  async function handleSearch(event) {
    event.preventDefault()
    if (!query.trim()) return
    setLoading(true)
    setError('')
    setWarnings([])
    try {
      const params = new URLSearchParams({
        q: query.trim(),
        source,
        limit: '12',
      })
      if (year.trim()) params.set('year', year.trim())
      if (author.trim()) params.set('author', author.trim())
      if (doi.trim()) params.set('doi', doi.trim())
      if (venue.trim()) params.set('venue', venue.trim())
      if (domain.trim()) params.set('domain', domain.trim())

      const data = await apiRequest(`/papers/search?${params.toString()}`)
      setPapers(data.papers || [])
      setProvidersUsed(data.providers_used || [])
      setWarnings(data.warnings || [])
    } catch (err) {
      setError(err.message || 'Scholarly search failed.')
    } finally {
      setLoading(false)
    }
  }

  async function handleSavePaper(paper) {
    try {
      await apiRequest('/papers/save', {
        method: 'POST',
        body: JSON.stringify(paper),
      })
      setSavedIds((prev) => ({ ...prev, [paper.external_id]: true }))
      onLibraryChanged?.()
    } catch (err) {
      setError(err.message || 'Unable to save paper.')
    }
  }

  return (
    <div className="page-stack">
      <div className="panel padded">
        <div className="panel-head-inline">
          <div>
            <p className="eyebrow">Scholarly Discovery</p>
            <h3>Search Verified Academic Databases</h3>
          </div>
          {providersUsed.length > 0 && (
            <span className="pill-badge">Sources: {providersUsed.join(', ')}</span>
          )}
        </div>

        <form className="search-form-grid" onSubmit={handleSearch}>
          <div className="search-main-row">
            <div className="input-with-icon">
              <Search size={16} />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Enter topic, paper title, keywords, or research question..."
                required
              />
            </div>
            <select value={source} onChange={(e) => setSource(e.target.value)} aria-label="Database provider">
              <option value="openalex">OpenAlex (Recommended)</option>
              <option value="all">OpenAlex + Crossref + arXiv</option>
              <option value="crossref">Crossref</option>
              <option value="arxiv">arXiv</option>
              <option value="pubmed">PubMed</option>
              <option value="semantic_scholar">Semantic Scholar</option>
            </select>
            <button className="btn-primary" type="submit" disabled={loading}>
              {loading ? 'Searching...' : 'Search'}
            </button>
          </div>

          <div className="filter-row-5">
            <input value={author} onChange={(e) => setAuthor(e.target.value)} placeholder="Author" />
            <input value={year} onChange={(e) => setYear(e.target.value)} placeholder="Year (e.g. 2024)" type="number" />
            <input value={doi} onChange={(e) => setDoi(e.target.value)} placeholder="DOI (10.xxxx/...)" />
            <input value={venue} onChange={(e) => setVenue(e.target.value)} placeholder="Journal / Conference" />
            <input value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="Research domain" />
          </div>
        </form>

        {error && <p className="inline-error">{error}</p>}
        {warnings.map((w) => (
          <p className="inline-warning" key={w}>{w}</p>
        ))}
      </div>

      {papers.length === 0 && !loading ? (
        <div className="panel padded empty-state">
          <h4>Search scholarly literature</h4>
          <p>Results display verified titles, authors, DOIs, citation counts, open-access status, and official publisher/PDF links.</p>
        </div>
      ) : (
        <div className="paper-results-list">
          {papers.map((paper) => (
            <article className="panel padded paper-card" key={paper.external_id}>
              <div className="paper-meta-row">
                <span className="tag">{paper.source}</span>
                {paper.publication_year && <span className="tag">{paper.publication_year}</span>}
                {paper.is_open_access && <span className="tag oa">Open Access</span>}
                {paper.citation_count !== null && paper.citation_count !== undefined && (
                  <span className="tag">{paper.citation_count} citations</span>
                )}
              </div>

              <h3>{paper.title}</h3>
              <p className="authors-line">
                {(paper.authors || []).slice(0, 6).join(', ') || 'Authors not listed'}
                {paper.venue ? ` · ${paper.venue}` : ''}
                {paper.doi ? ` · DOI: ${paper.doi}` : ''}
              </p>

              {paper.abstract && (
                <p className="abstract-copy">
                  {expandedPaper === paper.external_id
                    ? paper.abstract
                    : `${paper.abstract.slice(0, 280)}${paper.abstract.length > 280 ? '...' : ''}`}
                </p>
              )}

              <div className="paper-actions">
                {paper.abstract && paper.abstract.length > 280 && (
                  <button
                    className="btn-ghost-sm"
                    type="button"
                    onClick={() =>
                      setExpandedPaper(expandedPaper === paper.external_id ? null : paper.external_id)
                    }
                  >
                    {expandedPaper === paper.external_id ? 'Collapse abstract' : 'Read full abstract'}
                  </button>
                )}
                {paper.official_url && (
                  <a className="btn-ghost-sm" href={paper.official_url} target="_blank" rel="noreferrer">
                    <ExternalLink size={14} /> Publisher
                  </a>
                )}
                {paper.pdf_url && (
                  <a className="btn-ghost-sm" href={paper.pdf_url} target="_blank" rel="noreferrer">
                    <FileText size={14} /> Open PDF
                  </a>
                )}
                <button
                  className="btn-secondary-sm"
                  type="button"
                  disabled={Boolean(savedIds[paper.external_id])}
                  onClick={() => handleSavePaper(paper)}
                >
                  <Bookmark size={14} /> {savedIds[paper.external_id] ? 'Saved' : 'Save to library'}
                </button>
                <button
                  className="btn-primary-sm"
                  type="button"
                  onClick={() =>
                    onAnalyzeTopic(
                      `Explain the research significance and methodology of "${paper.title}" (${paper.publication_year || 'N/A'}).`,
                    )
                  }
                >
                  <Sparkles size={14} /> Ask AI
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}
