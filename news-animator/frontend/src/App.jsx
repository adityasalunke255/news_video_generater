import React, { useEffect, useState, useCallback } from 'react'
import axios from 'axios'
import { AnimatePresence, motion } from 'framer-motion'
import toast from 'react-hot-toast'
import NewsForm from './components/NewsForm.jsx'
import Loader from './components/Loader.jsx'
import VideoPlayer from './components/VideoPlayer.jsx'
import Gallery from './components/Gallery.jsx'
import ModalVideo from './components/ModalVideo.jsx'

// Prefer Vite env (set in .env.*). Fallback to dev default.
const API_BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000'

export default function App() {
  const [job, setJob] = useState(null)
  const [status, setStatus] = useState(null)
  const [polling, setPolling] = useState(false)
  const [media, setMedia] = useState([])
  const [mediaLoading, setMediaLoading] = useState(false)
  const [modalOpen, setModalOpen] = useState(false)
  const [modalSrc, setModalSrc] = useState(null)
  const [theme, setTheme] = useState(() => localStorage.getItem('theme') || 'dark')
  const [muted, setMuted] = useState(() => localStorage.getItem('muted') === 'true')

  const openModal = (url) => { setModalSrc(url); setModalOpen(true) }

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    localStorage.setItem('theme', theme)
  }, [theme])

  useEffect(() => {
    localStorage.setItem('muted', String(muted))
  }, [muted])

  const fetchMedia = useCallback(async () => {
    try {
      setMediaLoading(true)
      const { data } = await axios.get(`${API_BASE}/media-list`)
      const items = (data || []).map(x => ({
        ...x,
        fullUrl: `${API_BASE}${x.url}`,
        thumbUrl: x.thumbnail ? `${API_BASE}${x.thumbnail}` : null,
      }))
      setMedia(items)
    } catch (e) {
      // ignore
    } finally {
      setMediaLoading(false)
    }
  }, [])

  useEffect(() => { fetchMedia() }, [fetchMedia])

  // Start job callback
  const onStart = async (category) => {
    try {
      const { data } = await axios.post(`${API_BASE}/generate-news-video-async`, { category })
      setJob(data)
      setStatus({ status: 'queued', progress: 0, message: 'Queued', category, reused: data.reused })
      if (data.reused) {
        toast('Using an existing running job for this category')
      } else {
        toast.success('Job queued')
      }
      setPolling(true)
    } catch (e) {
      console.error(e)
      toast.error('Failed to start job')
    }
  }

  const onCancel = async () => {
    if (!job?.job_id) return
    try {
      await axios.post(`${API_BASE}/cancel/${job.job_id}`)
      toast('Job canceled')
      setPolling(false)
      const { data } = await axios.get(`${API_BASE}/status/${job.job_id}`)
      setStatus(data)
    } catch (e) {
      toast.error('Cancel failed')
    }
  }

  // Gentle chime using Web Audio API
  const playChime = useCallback(() => {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)()
      const now = ctx.currentTime
      const notes = [660, 880]
      notes.forEach((freq, i) => {
        const o = ctx.createOscillator()
        const g = ctx.createGain()
        o.type = 'sine'
        o.frequency.value = freq
        g.gain.setValueAtTime(0.0001, now + i * 0.08)
        g.gain.exponentialRampToValueAtTime(0.06, now + i * 0.08 + 0.02)
        g.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.08 + 0.25)
        o.connect(g).connect(ctx.destination)
        o.start(now + i * 0.08)
        o.stop(now + i * 0.08 + 0.28)
      })
    } catch {}
  }, [])

  // Poll status
  useEffect(() => {
    if (!polling || !job?.job_id) return
    const id = setInterval(async () => {
      try {
        const { data } = await axios.get(`${API_BASE}/status/${job.job_id}`)
        setStatus(data)
        if (data.status === 'completed') {
          toast.success('Video ready! 🎉')
          import('canvas-confetti').then(({ default: confetti }) => {
            confetti({ particleCount: 120, spread: 70, origin: { y: 0.6 } })
          }).catch(() => {})
          if (!muted) playChime()
          setPolling(false)
          fetchMedia()
        } else if (data.status === 'failed') {
          toast.error(data.message || 'Job failed')
          setPolling(false)
        } else if (data.status === 'canceled') {
          toast('Job canceled')
          setPolling(false)
        }
      } catch (e) {
        console.error(e)
        toast.error('Status error')
        setPolling(false)
      }
    }, 1200)
    return () => clearInterval(id)
  }, [polling, job?.job_id, fetchMedia, muted, playChime])

  const progress = status?.progress ?? 0
  const outputUrl = status?.output_url ? `${API_BASE}${status.output_url}` : null
  const isRunning = status && ['queued','running'].includes(status.status)

  const spring = { type: 'spring', stiffness: 120, damping: 20 }

  return (
    <div className="page">
      <header className="header header-animated">
        <motion.h1 initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} transition={spring}>
          News Animator
        </motion.h1>
        <p className="tag">Generate animated news videos with slideshow and narration</p>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
          <button className="btn secondary" onClick={() => setTheme(t => t === 'dark' ? 'light' : 'dark')}>
            Toggle {theme === 'dark' ? 'Light' : 'Dark'}
          </button>
          <button className="btn secondary" onClick={() => setMuted(m => !m)}>
            {muted ? 'Unmute' : 'Mute'}
          </button>
        </div>
      </header>

      <section className="card">
        <NewsForm onStart={onStart} busy={isRunning} />

        <AnimatePresence>
          {status && (
            <motion.div key="status" className="status" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={spring}>
              <div className="status-row">
                <span className={`pill ${status.status}`}>{status.status}</span>
                <span className="msg">{status.message}</span>
                {status.reused && <span className="hint">Reused existing job</span>}
                {isRunning && (
                  <button className="btn secondary" onClick={onCancel} style={{ marginLeft: 'auto' }}>Cancel</button>
                )}
              </div>
              <Loader progress={progress} />
            </motion.div>
          )}
        </AnimatePresence>
      </section>

      {outputUrl && (
        <motion.section className="card" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={spring}>
          <VideoPlayer src={outputUrl} />
          <div className="actions">
            <a className="btn" href={outputUrl} download>
              Download MP4
            </a>
            <button className="btn secondary" onClick={() => navigator.clipboard.writeText(outputUrl).then(() => toast('Link copied'))}>Copy Link</button>
            <button className="btn" onClick={() => openModal(outputUrl)}>Open Preview</button>
          </div>
        </motion.section>
      )}

      <motion.section className="card" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={spring}>
        <h3 style={{ marginTop: 0 }}>Recent Videos</h3>
        {mediaLoading ? (
          <div className="gallery">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="card media skeleton">
                <div className="media-row">
                  <div className="skeleton-bar" style={{ width: '60%' }} />
                  <div className="skeleton-bar" style={{ width: 60 }} />
                </div>
                <div className="media-actions" style={{ marginTop: 12 }}>
                  <div className="skeleton-pill" />
                  <div className="skeleton-pill" />
                </div>
              </div>
            ))}
          </div>
        ) : (
          <Gallery items={media} onOpen={(url) => openModal(url)} />
        )}
      </motion.section>

      <footer className="footer">Made with ❤️ — animated UI powered by Framer Motion</footer>

      <ModalVideo open={modalOpen} onClose={() => setModalOpen(false)} src={modalSrc} />
    </div>
  )
}