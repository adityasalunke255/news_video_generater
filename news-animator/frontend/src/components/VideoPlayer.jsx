import React from 'react'
import { motion } from 'framer-motion'

export default function VideoPlayer({ src }) {
  return (
    <motion.div className="video-wrap" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
      <video src={src} controls playsInline style={{ width: '100%', borderRadius: 12 }} />
    </motion.div>
  )
}