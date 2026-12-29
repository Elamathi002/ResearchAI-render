import { useCallback, useEffect, useState } from 'react'
import { Download, ExternalLink, Search, Sparkles, Trash2 } from 'lucide-react'
import { apiRequest, downloadAuthenticatedFile } from '../api/client'

export default function LibraryView({ onRefreshDocuments, onAnalyzeDocument }) {
  const [items, setItems] = useState([])
  const [folders, setFolders] = useState([])
  const [q, setQ] = useState('')
  const [year, setYear] = useState('')
  const [author, setAuthor] = useState('')
  const [topic, setTopic] = useState('')
  const [folder, setFolder] = useState('')
  const [itemType, setItemType] = useState('all')
  const [sort, setSort] = useState('newest')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const loadLibrary = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const params = new URLSearchParams({ item_type: itemType, sort })
      if (q.trim()) params.set('q', q.trim())
      if (year.trim()) params.set('year', year.trim())
      if (author.trim()) params.set('author', author.trim())
      if (topic.trim()) params.set('topic', topic.trim())
      if (folder) params.set('folder', folder)

      const data = await apiRequest(`/library?${params.toString()}`)
      setItems(data.items || [])
      setFolders(data.folders || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [itemType, sort, q, year, author, topic, folder])

  useEffect(() => {
    let cancelled = false
    async function loadInitialLibrary() {
      try {
        const data = await apiRequest(`/library?item_type=${encodeURIComponent(itemType)}&sort=${encodeURIComponent(sort)}`)
        if (!cancelled) {
          setItems(data.items || [])
          setFolders(data.folders || [])
        }
      } catch (err) {
        if (!cancelled) setError(err.message)
      }
    }
    void loadInitialLibrary()
    return () => {
      cancelled = true
    }
  }, [itemType, sort])

  async function handleDelete(item) {
    try {
      if (item.item_type === 'uploaded_document') {
        await apiRequest(`/documents/${item.id}`, { method: 'DELETE' })
        await onRefreshDocuments?.()
      } else {
        await apiRequest(`/papers/saved/${item.id}`, { method: 'DELETE' })
      }
      await loadLibrary()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="page-stack">
      <div className="panel padded">
        <div className="panel-head-inline">
          <div>
            <p className="eyebrow">Personal Knowledge Base</p>
            <h3>My Research Library ({items.length})</h3>
          </div>
          <button className="btn-ghost-sm" type="button" onClick={loadLibrary}>Refresh</button>
        </div>

        <div className="filter-row-6">
          <div className="input-with-icon">
            <Search size={15} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title, abstract, tags..." />
          </div>
          <input value={author} onChange={(e) => setAuthor(e.target.value)} placeholder="Author" />
          <input value={year} onChange={(e) => setYear(e.target.value)} placeholder="Year" type="number" />
          <input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="Topic / keyword" />
          <select value={folder} onChange={(e) => setFolder(e.target.value)}>
            <option value="">All folders</option>
            {folders.map((f) => (
              <option key={f} value={f}>{f}</option>
            ))}
          </select>
          <select value={itemType} onChange={(e) => setItemType(e.target.value)}>
            <option value="all">All items</option>
            <option value="uploaded">Uploaded PDFs</option>
            <option value="saved">Saved Papers</option>
          </select>
        </div>

        <div className="sort-bar">
          <label>
            Sort by:
            <select value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="newest">Newest added</option>
              <option value="oldest">Oldest added</option>
              <option value="year_desc">Publication year</option>
              <option value="title">Title (A–Z)</option>
            </select>
          </label>
        </div>

        {error && <p className="inline-error">{error}</p>}
      </div>

      {loading ? (
        <div className="panel padded">Loading library...</div>
      ) : items.length === 0 ? (
        <div className="panel padded empty-state">
          <h4>Your library is empty</h4>
          <p>Upload PDFs or save scholarly discoveries to organize folders, tags, and analyses.</p>
        </div>
      ) : (
        <div className="paper-results-list">
          {items.map((item) => (
            <article className="panel padded paper-card" key={`${item.item_type}-${item.id}`}>
              <div className="paper-meta-row">
                <span className="tag">{item.item_type === 'uploaded_document' ? 'Uploaded PDF' : item.source}</span>
                {item.year && <span className="tag">{item.year}</span>}
                <span className="tag">{item.folder}</span>
                {(item.tags || []).map((t) => (
                  <span className="tag" key={t}>#{t}</span>
                ))}
              </div>
              <h3>{item.title}</h3>
              <p className="authors-line">
                {(item.authors || []).join(', ') || 'Authors not specified'}
                {item.doi ? ` · DOI: ${item.doi}` : ''}
              </p>
              {item.abstract && <p className="abstract-copy">{item.abstract.slice(0, 240)}...</p>}
              <div className="paper-actions">
                {item.item_type === 'uploaded_document' ? (
                  <>
                    <button
                      className="btn-primary-sm"
                      type="button"
                      onClick={() => onAnalyzeDocument(item.id, 'Paper Summarization')}
                    >
                      <Sparkles size={14} /> Analyze
                    </button>
                    <button
                      className="btn-ghost-sm"
                      type="button"
                      onClick={() => downloadAuthenticatedFile(`/documents/${item.id}/download`, item.original_filename)}
                    >
                      <Download size={14} /> Download PDF
                    </button>
                  </>
                ) : (
                  <>
                    {item.official_url && (
                      <a className="btn-ghost-sm" href={item.official_url} target="_blank" rel="noreferrer">
                        <ExternalLink size={14} /> Publisher
                      </a>
                    )}
                    {item.pdf_url && (
                      <a className="btn-ghost-sm" href={item.pdf_url} target="_blank" rel="noreferrer">
                        <Download size={14} /> Open PDF
                      </a>
                    )}
                  </>
                )}
                <button
                  className="btn-ghost-sm danger"
                  type="button"
                  onClick={() => handleDelete(item)}
                >
                  <Trash2 size={14} /> Delete
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}
