import { useState } from 'react'
import {
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  FileSearch,
  FileText,
  GitCompare,
  Layers,
  Mic,
  Moon,
  Search,
  ShieldCheck,
  Sparkles,
  Sun,
  Upload,
} from 'lucide-react'
import { apiRequest } from '../api/client'
import BrandLogo from './BrandLogo'

export default function LandingPage({
  theme,
  onToggleTheme,
  onOpenAuth,
  isAuthenticated,
  onEnterWorkspace,
}) {
  const [previewQuery, setPreviewQuery] = useState('retrieval augmented generation')
  const [previewResults, setPreviewResults] = useState([])
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const [openFaq, setOpenFaq] = useState(0)

  async function runPreviewSearch(event) {
    event.preventDefault()
    if (!previewQuery.trim()) return
    setPreviewLoading(true)
    setPreviewError('')
    try {
      const data = await apiRequest(
        `/papers/search?q=${encodeURIComponent(previewQuery.trim())}&source=openalex&limit=4`,
        { skipAuth: true },
      )
      setPreviewResults(data.papers || [])
      if ((data.papers || []).length === 0) {
        setPreviewError('No matching papers found in OpenAlex for that query.')
      }
    } catch (err) {
      setPreviewError(err.message || 'Unable to query OpenAlex right now.')
    } finally {
      setPreviewLoading(false)
    }
  }

  const features = [
    {
      icon: Search,
      title: 'Scholarly Paper Discovery',
      desc: 'Query OpenAlex, Crossref, arXiv, PubMed, and Semantic Scholar with verified DOIs and open-access links.',
    },
    {
      icon: FileText,
      title: 'PyMuPDF Text & Section Extraction',
      desc: 'Parse abstracts, methods, results, page numbers, and references from uploaded research PDFs.',
    },
    {
      icon: Sparkles,
      title: 'Grounded AI Research Agent',
      desc: 'Ask questions backed by OpenAlex metadata and your ChromaDB RAG document chunks with page citations.',
    },
    {
      icon: GitCompare,
      title: 'Multi-Paper Comparison',
      desc: 'Compare datasets, algorithms, metrics, strengths, and conflicting findings side by side.',
    },
    {
      icon: Layers,
      title: 'Research Gap Detection',
      desc: 'Surface author-reported limitations, missing experiments, and clearly labeled research hypotheses.',
    },
    {
      icon: Mic,
      title: 'Voice Research Assistant',
      desc: 'Speak questions via Web Speech API and hear backend-grounded Llama responses read aloud.',
    },
  ]

  const faqs = [
    {
      q: 'How does ResearchAI prevent fabricated citations?',
      a: 'Every paper citation comes directly from OpenAlex, Crossref, arXiv, PubMed, or Semantic Scholar API responses, or from indexed pages of PDFs you uploaded. The AI prompt strictly forbids inventing authors, DOIs, or URLs.',
    },
    {
      q: 'Are my uploaded research PDFs kept private?',
      a: 'Yes. Uploaded PDFs are stored outside the public web directory, isolated per user account, and indexed in user-specific ChromaDB collections. When you invoke AI analysis, relevant excerpts are sent to your configured Llama endpoint.',
    },
    {
      q: 'What happens if a Llama endpoint is not configured yet?',
      a: 'Scholarly search, PDF upload and PyMuPDF extraction, personal library, templates, and metadata report exports work immediately. AI chat and synthesis endpoints clearly prompt you to configure LLAMA_BASE_URL in .env.',
    },
    {
      q: 'Can I export literature syntheses for my thesis or paper?',
      a: 'Yes. You can export structured academic reports as PDF, DOCX, CSV, or Excel spreadsheets, and save customizable outlines across 14 academic templates.',
    },
  ]

  return (
    <div className="landing-page">
      <header className="landing-nav">
        <div className="landing-nav-inner">
          <a className="brand" href="#home">
            <BrandLogo size="md" showText />
          </a>

          <nav className="landing-links" aria-label="Landing navigation">
            <a href="#home">Home</a>
            <a href="#features">Features</a>
            <a href="#discover-preview">Discover Papers</a>
            <a href="#how-it-works">How It Works</a>
            <a href="#pricing">Pricing</a>
            <a href="#about">About</a>
            <a href="#contact">Contact</a>
          </nav>

          <div className="landing-cta">
            <button
              className="icon-button"
              type="button"
              onClick={onToggleTheme}
              aria-label="Toggle color theme"
              title="Toggle light/dark mode"
            >
              {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
            </button>
            {isAuthenticated ? (
              <button className="btn-primary" type="button" onClick={onEnterWorkspace}>
                Open Workspace <ArrowRight size={15} />
              </button>
            ) : (
              <>
                <button className="btn-ghost" type="button" onClick={() => onOpenAuth('signin')}>
                  Login
                </button>
                <button className="btn-ghost" type="button" onClick={() => onOpenAuth('register')}>
                  Register
                </button>
                <button className="btn-primary" type="button" onClick={() => onOpenAuth('register')}>
                  Get Started <ArrowRight size={15} />
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      <main>
        <section id="home" className="hero-section">
          <div className="hero-copy">
            <span className="pill-badge">
              <Sparkles size={13} /> AI-powered academic research
            </span>
            <h1>Turn complex research into clear direction.</h1>
            <p className="hero-subtitle">
              Find credible papers, make sense of the evidence, and uncover what to explore next—all
              in one focused workspace.
            </p>
            <div className="hero-buttons">
              <a className="btn-primary lg" href="#discover-preview">
                <Search size={16} /> Discover Papers
              </a>
              <button
                className="btn-secondary lg"
                type="button"
                onClick={() => (isAuthenticated ? onEnterWorkspace() : onOpenAuth('register'))}
              >
                Start Researching <ArrowRight size={16} />
              </button>
            </div>
            <div className="trust-row">
              <span><ShieldCheck size={15} /> User-isolated PDF storage</span>
              <span><BookOpen size={15} /> OpenAlex, Crossref, arXiv &amp; PubMed</span>
              <span><FileSearch size={15} /> Page-cited RAG answers</span>
            </div>
          </div>

          <div className="hero-preview" aria-label="AI Research Dashboard Preview">
            <div className="preview-window">
              <div className="preview-topbar">
                <span className="dot" /><span className="dot" /><span className="dot" />
                <small>ResearchAI <span>Workspace preview</span></small>
              </div>
              <div className="preview-grid">
                <div className="preview-card">
                  <span className="eyebrow">01 / Discover</span>
                  <strong>OpenAlex + Crossref + arXiv</strong>
                  <p>Verified DOIs, open-access PDFs &amp; citation metadata</p>
                </div>
                <div className="preview-card">
                  <span className="eyebrow">02 / Understand</span>
                  <strong>PyMuPDF + ChromaDB</strong>
                  <p>Page-indexed chunks for grounded document Q&amp;A</p>
                </div>
                <div className="preview-card wide">
                  <span className="eyebrow">03 / Synthesize</span>
                  <strong>Structured Summaries, Comparison &amp; Gap Matrix</strong>
                  <p>
                    Compare methodologies, inspect semantic similarity, and export academic PDF/DOCX/CSV reports.
                  </p>
                </div>
              </div>
              <div className="preview-footnote">
                <ShieldCheck size={14} />
                Evidence-linked answers. Sources you can verify.
              </div>
            </div>
          </div>
        </section>

        <section id="features" className="landing-section">
          <div className="section-head">
            <p className="eyebrow">Capabilities</p>
            <h2>Everything required for rigorous literature review</h2>
          </div>
          <div className="feature-grid">
            {features.map((item) => {
              const Icon = item.icon
              return (
                <article className="feature-card" key={item.title}>
                  <div className="feature-icon"><Icon size={19} /></div>
                  <h3>{item.title}</h3>
                  <p>{item.desc}</p>
                </article>
              )
            })}
          </div>
        </section>

        <section id="how-it-works" className="landing-section alt-surface">
          <div className="section-head">
            <p className="eyebrow">Academic Research Workflow</p>
            <h2>How ResearchAI works from query to report</h2>
          </div>
          <div className="workflow-steps">
            {[
              ['01', 'Discover & Collect', 'Search live scholarly indexes or drag-and-drop your PDF library.', Search],
              ['02', 'Extract & Index', 'PyMuPDF parses sections and pages; ChromaDB indexes overlapping chunks.', Upload],
              ['03', 'Analyze & Compare', 'Run grounded Llama Q&A, structured extraction, similarity & gap analysis.', GitCompare],
              ['04', 'Synthesize & Export', 'Generate citations-backed PDF, DOCX, CSV, or Excel academic reports.', FileText],
            ].map(([num, title, desc, Icon]) => (
              <div className="workflow-card" key={num}>
                <div className="workflow-num">{num}</div>
                <Icon size={20} className="workflow-icon" />
                <h3>{title}</h3>
                <p>{desc}</p>
              </div>
            ))}
          </div>
        </section>

        <section id="discover-preview" className="landing-section">
          <div className="section-head">
            <p className="eyebrow">Live Scholarly Integration</p>
            <h2>Try live OpenAlex Paper Discovery</h2>
            <p className="section-sub">
              Results below are fetched in real time from OpenAlex through the ResearchAI backend API.
            </p>
          </div>

          <form className="search-bar-lg" onSubmit={runPreviewSearch}>
            <Search size={18} />
            <input
              value={previewQuery}
              onChange={(e) => setPreviewQuery(e.target.value)}
              placeholder="Search by topic, title, author, or DOI..."
              aria-label="Search academic papers"
            />
            <button className="btn-primary" type="submit" disabled={previewLoading}>
              {previewLoading ? 'Searching...' : 'Search OpenAlex'}
            </button>
          </form>

          {previewError && <p className="inline-error">{previewError}</p>}

          {previewResults.length > 0 && (
            <div className="preview-results">
              {previewResults.map((paper) => (
                <article className="paper-preview-card" key={paper.external_id}>
                  <div className="paper-meta-row">
                    <span className="tag">{paper.publication_year || 'N/A'}</span>
                    <span className="tag">{paper.source}</span>
                    {paper.is_open_access && <span className="tag oa">Open Access</span>}
                  </div>
                  <h3>{paper.title}</h3>
                  <p className="authors-line">
                    {(paper.authors || []).slice(0, 4).join(', ') || 'Authors unavailable'}
                    {paper.venue ? ` · ${paper.venue}` : ''}
                  </p>
                  {paper.abstract && (
                    <p className="abstract-snippet">{paper.abstract.slice(0, 240)}...</p>
                  )}
                  <div className="paper-links">
                    {paper.official_url && (
                      <a href={paper.official_url} target="_blank" rel="noreferrer">
                        Official Link
                      </a>
                    )}
                    {paper.pdf_url && (
                      <a href={paper.pdf_url} target="_blank" rel="noreferrer">
                        Open PDF
                      </a>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>

        <section id="pricing" className="landing-section alt-surface">
          <div className="section-head">
            <p className="eyebrow">Plans</p>
            <h2>Transparent plans for students, researchers, and labs</h2>
          </div>
          <div className="pricing-grid">
            {[
              {
                name: 'Free',
                price: '₹0',
                desc: 'For exploring scholarly search and core PDF workflows.',
                items: ['5 PDF uploads / month', '25 AI questions / month', 'OpenAlex discovery', 'Basic paper summaries'],
              },
              {
                name: 'Student',
                price: '₹99',
                desc: 'For coursework, literature reviews, and thesis drafting.',
                items: ['30 PDF uploads / month', '200 AI questions / month', 'Multi-paper comparison', 'PDF & DOCX reports'],
              },
              {
                name: 'Researcher',
                price: '₹399',
                featured: true,
                desc: 'For active scholars synthesizing large reading lists.',
                items: ['150 PDF uploads / month', '1,000 AI questions / month', 'Similarity & gap detection', 'All export formats (PDF/DOCX/CSV/XLSX)'],
              },
              {
                name: 'Institutional',
                price: '₹599',
                desc: 'For university departments and research groups.',
                items: ['1,000 PDF uploads / month', '5,000 AI questions / month', 'Shared research projects', 'Audit logging & admin controls'],
              },
            ].map((plan) => (
              <div className={`pricing-card ${plan.featured ? 'featured' : ''}`} key={plan.name}>
                <h3>{plan.name}</h3>
                <div className="price-line">
                  <strong>{plan.price}</strong>
                  <span>/month</span>
                </div>
                <p>{plan.desc}</p>
                <ul>
                  {plan.items.map((f) => (
                    <li key={f}><Check size={14} /> {f}</li>
                  ))}
                </ul>
                <button
                  className={plan.featured ? 'btn-primary full' : 'btn-secondary full'}
                  type="button"
                  onClick={() => (isAuthenticated ? onEnterWorkspace() : onOpenAuth('register'))}
                >
                  Choose {plan.name}
                </button>
              </div>
            ))}
          </div>
        </section>

        <section id="about" className="landing-section">
          <div className="section-head">
            <p className="eyebrow">Built for Academic Integrity</p>
            <h2>Designed around verifiable evidence, not guesswork</h2>
          </div>
          <div className="benefits-grid">
            <div className="benefit-box">
              <h3>Zero Fabricated Citations</h3>
              <p>Scholarly outputs separate AI explanations from retrieved OpenAlex metadata and uploaded PDF page citations.</p>
            </div>
            <div className="benefit-box">
              <h3>Honest Semantic Similarity</h3>
              <p>Embedding similarity highlights overlapping themes and methods—never misrepresented as a plagiarism score.</p>
            </div>
            <div className="benefit-box">
              <h3>Explicit Hypothesis Labeling</h3>
              <p>Research gap suggestions are grounded in author-reported limitations and labeled as candidate hypotheses.</p>
            </div>
          </div>
        </section>

        <section className="landing-section alt-surface">
          <div className="section-head">
            <p className="eyebrow">FAQ</p>
            <h2>Frequently Asked Questions</h2>
          </div>
          <div className="faq-list">
            {faqs.map((item, idx) => (
              <div className="faq-item" key={item.q}>
                <button
                  className="faq-question"
                  type="button"
                  onClick={() => setOpenFaq(openFaq === idx ? -1 : idx)}
                >
                  <span>{item.q}</span>
                  <ChevronDown size={17} className={openFaq === idx ? 'rotated' : ''} />
                </button>
                {openFaq === idx && <p className="faq-answer">{item.a}</p>}
              </div>
            ))}
          </div>
        </section>
      </main>

      <footer id="contact" className="landing-footer">
        <div className="footer-inner">
          <div>
            <div className="brand">
              <BrandLogo size="md" showText />
            </div>
            <p>Your Intelligent Research Assistant for grounded academic discovery, analysis, and synthesis.</p>
          </div>
          <div>
            <h4>Platform</h4>
            <a href="#features">Features</a>
            <a href="#discover-preview">Discover Papers</a>
            <a href="#pricing">Pricing</a>
          </div>
          <div>
            <h4>Contact &amp; Docs</h4>
            <a href="/docs" target="_blank" rel="noreferrer">OpenAPI / Swagger Docs</a>
            <a href="mailto:support@researchai.local">support@researchai.local</a>
          </div>
        </div>
      </footer>
    </div>
  )
}
