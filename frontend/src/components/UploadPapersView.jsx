import { useEffect, useRef, useState } from 'react'
import { Download, FileText, FolderPlus, Trash2, Upload } from 'lucide-react'
import { apiRequest, downloadAuthenticatedFile } from '../api/client'

export default function UploadPapersView({ documents, onRefreshDocuments, onSelectForAnalysis }) {
  const [projects, setProjects] = useState([])
  const [selectedProject, setSelectedProject] = useState('')
  const [newProjectName, setNewProjectName] = useState('')
  const [folder, setFolder] = useState('General')
  const [tags, setTags] = useState('')
  const [isDragging, setIsDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [progressMsg, setProgressMsg] = useState('')
  const [error, setError] = useState('')
  const [selectedDocDetail, setSelectedDocDetail] = useState(null)
  const fileInputRef = useRef(null)

  async function loadProjects() {
    try {
      const data = await apiRequest('/documents/projects')
      setProjects(data.projects || [])
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    let cancelled = false
    async function loadInitialProjects() {
      try {
        const data = await apiRequest('/documents/projects')
        if (!cancelled) setProjects(data.projects || [])
      } catch {
        // Ignore initial project-list failures.
      }
    }
    void loadInitialProjects()
    return () => {
      cancelled = true
    }
  }, [])

  async function handleCreateProject(event) {
    event.preventDefault()
    if (!newProjectName.trim()) return
    try {
      const res = await apiRequest('/documents/projects', {
        method: 'POST',
        body: JSON.stringify({ name: newProjectName.trim() }),
      })
      setNewProjectName('')
      await loadProjects()
      if (res.project?.id) setSelectedProject(res.project.id)
    } catch (err) {
      setError(err.message)
    }
  }

  async function uploadFiles(fileList) {
    const files = Array.from(fileList || [])
    if (!files.length) return
    setUploading(true)
    setError('')
    setProgressMsg(`Uploading and extracting ${files.length} PDF(s)...`)

    try {
      const formData = new FormData()
      files.forEach((f) => formData.append('files', f))
      formData.append('folder', folder || 'General')
      formData.append('tags', tags)
      if (selectedProject) formData.append('project_id', selectedProject)

      const res = await apiRequest('/documents/upload', {
        method: 'POST',
        body: formData,
      })

      const uploadedList = res.uploaded || []
      const uploadedCount = uploadedList.length
      const queuedCount = uploadedList.filter((d) => d.status === 'queued').length
      const dupCount = (res.skipped_duplicates || []).length
      setProgressMsg(
        (queuedCount > 0
          ? `Uploaded ${uploadedCount} PDF(s); ${queuedCount} queued for background extraction.`
          : `Processed ${uploadedCount} PDF(s).`) +
          (dupCount > 0 ? ` Skipped ${dupCount} duplicate file(s) already in your library.` : ''),
      )
      await onRefreshDocuments()
    } catch (err) {
      setError(err.message || 'Upload failed.')
      setProgressMsg('')
    } finally {
      setUploading(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  async function inspectDocument(docId) {
    try {
      const data = await apiRequest(`/documents/${docId}`)
      setSelectedDocDetail(data.document)
    } catch (err) {
      setError(err.message)
    }
  }

  async function handleDelete(docId) {
    try {
      await apiRequest(`/documents/${docId}`, { method: 'DELETE' })
      if (selectedDocDetail?.id === docId) setSelectedDocDetail(null)
      await onRefreshDocuments()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="page-stack">
      <div className="panel padded">
        <div className="panel-head-inline">
          <div>
            <p className="eyebrow">Private PDF Pipeline</p>
            <h3>Upload Research Papers (PyMuPDF + ChromaDB RAG)</h3>
          </div>
          <span className="pill-badge">Stored privately · User isolated</span>
        </div>

        <div className="upload-meta-grid">
          <label>
            Folder
            <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="e.g. Literature Review" />
          </label>
          <label>
            Tags (comma-separated)
            <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="transformers, rag, nlp" />
          </label>
          <label>
            Research Project
            <select value={selectedProject} onChange={(e) => setSelectedProject(e.target.value)}>
              <option value="">No specific project</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </label>
        </div>

        <form className="inline-project-form" onSubmit={handleCreateProject}>
          <input
            value={newProjectName}
            onChange={(e) => setNewProjectName(e.target.value)}
            placeholder="New research project name..."
          />
          <button className="btn-secondary-sm" type="submit">
            <FolderPlus size={14} /> Create project
          </button>
        </form>

        <div
          className={`dropzone ${isDragging ? 'dragging' : ''}`}
          onDragOver={(e) => {
            e.preventDefault()
            setIsDragging(true)
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault()
            setIsDragging(false)
            uploadFiles(e.dataTransfer.files)
          }}
          onClick={() => fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') fileInputRef.current?.click()
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,.pdf"
            multiple
            hidden
            onChange={(e) => uploadFiles(e.target.files)}
          />
          <Upload size={28} />
          <h4>{uploading ? 'Processing PDFs...' : 'Drag and drop PDF papers here, or click to browse'}</h4>
          <p>Multiple PDFs supported · Automatic duplicate detection · Page-level text &amp; section extraction</p>
        </div>

        {progressMsg && <p className="auth-notice">{progressMsg}</p>}
        {error && <p className="inline-error">{error}</p>}
      </div>

      <div className="overview-grid equal">
        <div className="panel padded">
          <div className="panel-head-inline">
            <div>
              <p className="eyebrow">Indexed PDFs</p>
              <h3>Your Uploaded Documents ({documents.length})</h3>
            </div>
          </div>
          <div className="list-body">
            {documents.length === 0 ? (
              <div className="empty-state compact"><p>No PDFs uploaded yet.</p></div>
            ) : (
              documents.map((doc) => (
                <div className="doc-row" key={doc.id}>
                  <div>
                    <strong>{doc.title}</strong>
                    <small>
                      {doc.original_filename} · {doc.page_count} pages · {doc.chunk_count} RAG chunks · {doc.folder}
                    </small>
                    {doc.error_message && <p className="inline-warning">{doc.error_message}</p>}
                  </div>
                  <div className="row-actions">
                    <button className="btn-ghost-sm" type="button" onClick={() => inspectDocument(doc.id)}>
                      <FileText size={14} /> Inspect
                    </button>
                    <button
                      className="btn-ghost-sm"
                      type="button"
                      onClick={() => downloadAuthenticatedFile(`/documents/${doc.id}/download`, doc.original_filename)}
                    >
                      <Download size={14} />
                    </button>
                    <button
                      className="btn-ghost-sm danger"
                      type="button"
                      onClick={() => handleDelete(doc.id)}
                      aria-label={`Delete ${doc.title}`}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="panel padded">
          <div className="panel-head-inline">
            <div>
              <p className="eyebrow">PyMuPDF Extraction</p>
              <h3>{selectedDocDetail ? selectedDocDetail.title : 'Select a document to inspect'}</h3>
            </div>
            {selectedDocDetail && (
              <button
                className="btn-primary-sm"
                type="button"
                onClick={() => onSelectForAnalysis(selectedDocDetail.id, 'Paper Summarization')}
              >
                Summarize
              </button>
            )}
          </div>
          {selectedDocDetail ? (
            <div className="doc-detail-box">
              <p><strong>Authors:</strong> {(selectedDocDetail.authors || []).join(', ') || 'Not detected'}</p>
              <p><strong>Year / DOI:</strong> {selectedDocDetail.year || 'N/A'} · {selectedDocDetail.doi || 'No DOI detected'}</p>
              <p><strong>Sections detected:</strong> {(selectedDocDetail.sections_available || []).join(', ') || 'None'}</p>
              {selectedDocDetail.abstract && (
                <div className="excerpt-box">
                  <strong>Extracted Abstract</strong>
                  <p>{selectedDocDetail.abstract}</p>
                </div>
              )}
              <div className="excerpt-box">
                <strong>Extracted Text Preview</strong>
                <pre>{(selectedDocDetail.extracted_text || 'No text extracted.').slice(0, 1400)}</pre>
              </div>
            </div>
          ) : (
            <div className="empty-state compact"><p>Click "Inspect" on any uploaded document to view extracted sections and metadata.</p></div>
          )}
        </div>
      </div>
    </div>
  )
}
