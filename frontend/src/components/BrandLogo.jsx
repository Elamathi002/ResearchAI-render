import logoImg from '../assets/logo.png'

export default function BrandLogo({ size = 'md', showText = true }) {
  return (
    <span className={`brand-logo-wrap size-${size}`}>
      <span className="brand-logo-frame">
        <img src={logoImg} alt="ResearchAI logo" className="brand-logo-img" />
      </span>
      {showText && <span className="brand-logo-text">ResearchAI</span>}
    </span>
  )
}
