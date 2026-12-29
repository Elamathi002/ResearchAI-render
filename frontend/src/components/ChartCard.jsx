import { useEffect, useRef } from 'react'
import {
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  Chart,
  DoughnutController,
  Filler,
  Legend,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
  Tooltip,
} from 'chart.js'
import { Download } from 'lucide-react'

Chart.register(
  BarController,
  BarElement,
  LineController,
  LineElement,
  PointElement,
  DoughnutController,
  ArcElement,
  CategoryScale,
  LinearScale,
  Tooltip,
  Legend,
  Filler,
)

export default function ChartCard({
  title,
  subtitle,
  type = 'bar',
  labels = [],
  datasets = [],
  emptyMessage = 'No data available yet.',
  allowDownload = false,
}) {
  const canvasRef = useRef(null)
  const chartRef = useRef(null)

  const hasData = labels.length > 0 && datasets.some((ds) => (ds.data || []).length > 0)

  useEffect(() => {
    if (!hasData || !canvasRef.current) return
    if (chartRef.current) {
      chartRef.current.destroy()
    }

    const styles = getComputedStyle(document.documentElement)
    const textColor = styles.getPropertyValue('--text-muted').trim() || '#8e99ae'
    const gridColor = styles.getPropertyValue('--border-subtle').trim() || 'rgba(148,163,184,0.12)'

    chartRef.current = new Chart(canvasRef.current, {
      type,
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            display: type === 'doughnut' || datasets.length > 1,
            labels: { color: textColor, boxWidth: 12, font: { size: 11 } },
          },
        },
        scales:
          type === 'doughnut'
            ? {}
            : {
                x: {
                  ticks: { color: textColor, font: { size: 11 } },
                  grid: { color: gridColor },
                },
                y: {
                  beginAtZero: true,
                  ticks: { color: textColor, precision: 0, font: { size: 11 } },
                  grid: { color: gridColor },
                },
              },
      },
    })

    return () => {
      if (chartRef.current) {
        chartRef.current.destroy()
        chartRef.current = null
      }
    }
  }, [type, labels, datasets, hasData])

  function handleDownload() {
    if (!canvasRef.current) return
    const url = canvasRef.current.toDataURL('image/png')
    const a = document.createElement('a')
    a.href = url
    a.download = `${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}.png`
    a.click()
  }

  return (
    <div className="panel chart-panel">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">{subtitle}</p>
          <h3>{title}</h3>
        </div>
        {allowDownload && hasData && (
          <button className="btn-ghost-sm" type="button" onClick={handleDownload} title="Download chart PNG">
            <Download size={14} /> PNG
          </button>
        )}
      </div>
      <div className="chart-body">
        {hasData ? (
          <canvas ref={canvasRef} />
        ) : (
          <div className="empty-state compact">
            <p>{emptyMessage}</p>
          </div>
        )}
      </div>
    </div>
  )
}
