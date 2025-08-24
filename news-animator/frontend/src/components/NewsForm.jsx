import React, { useState } from 'react'
import { motion } from 'framer-motion'

export default function NewsForm({ onStart, busy }) {
  const [category, setCategory] = useState('technology')
  const handleSubmit = (e) => {
    e.preventDefault()
    if (!category?.trim() || busy) return
    onStart(category.trim())
  }
  return (
    <form onSubmit={handleSubmit} className="form">
      <label>Category</label>
      <input value={category} onChange={(e) => setCategory(e.target.value)} placeholder="e.g., technology, sports, business" />
      <motion.button whileHover={{ scale: busy ? 1 : 1.03 }} whileTap={{ scale: busy ? 1 : 0.98 }} className="btn" disabled={busy}>
        {busy ? 'Working…' : 'Generate Video'}
      </motion.button>
    </form>
  )
}