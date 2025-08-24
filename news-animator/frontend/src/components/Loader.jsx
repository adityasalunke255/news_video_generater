import React from 'react'
import { motion } from 'framer-motion'

export default function Loader({ progress = 0 }) {
  return (
    <div className="loader">
      <div className="bar">
        <motion.div className="fill" initial={{ width: 0 }} animate={{ width: `${progress}%` }} transition={{ ease: 'easeOut' }} />
      </div>
      <div className="progress-row">
        <motion.span key={progress} initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
          {Math.round(progress)}%
        </motion.span>
      </div>
    </div>
  )
}