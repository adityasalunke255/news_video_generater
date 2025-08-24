import React from 'react'
import { motion } from 'framer-motion'

export default function Gallery({ items = [], onOpen }) {
  if (!items.length) return null
  const canShare = typeof navigator !== 'undefined' && !!navigator.share
  const handleShare = async (url, name) => {
    try {
      if (canShare) await navigator.share({ title: name, url })
      else await navigator.clipboard.writeText(url)
    } catch {}
  }
  return (
    <div className="gallery">
      {items.map((it, i) => (
        <motion.a
          key={it.url + i}
          className="card media"
          href={it.fullUrl}
          target="_blank"
          rel="noreferrer"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          whileHover={{ scale: 1.01 }}
          onClick={(e) => { e.preventDefault(); onOpen?.(it.fullUrl) }}
        >
          {it.thumbUrl && (
            <img className="thumb" src={it.thumbUrl} alt={it.name} loading="lazy" />
          )}
          <div className="media-row">
            <div className="media-name">{it.name}</div>
            <div className="media-meta">{(it.size/1024/1024).toFixed(1)} MB</div>
          </div>
          <div className="media-actions">
            <button className="btn secondary" onClick={(e)=>{e.preventDefault(); onOpen?.(it.fullUrl)}}>Open</button>
            <a className="btn" href={it.fullUrl} download>Download</a>
            <button className="btn secondary" onClick={(e)=>{e.preventDefault(); handleShare(it.fullUrl, it.name)}}>
              Share
            </button>
          </div>
        </motion.a>
      ))}
    </div>
  )
}
