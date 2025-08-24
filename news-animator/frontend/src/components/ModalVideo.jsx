import React, { useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'

export default function ModalVideo({ open, onClose, src }) {
  useEffect(() => {
    if (!open) return
    const onKey = (e) => { if (e.key === 'Escape') onClose?.() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            className="modal-backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.div
            className="modal"
            initial={{ opacity: 0, y: 20, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 10, scale: 0.98 }}
            transition={{ type: 'spring', stiffness: 180, damping: 18 }}
          >
            <div className="modal-head">
              <div className="modal-title">Preview</div>
              <button className="btn secondary" onClick={onClose}>Close</button>
            </div>
            <div className="modal-body">
              {src && (
                <video src={src} controls style={{ width: '100%', borderRadius: 12 }} />
              )}
            </div>
          </motion.div>
        </>
      )}
    </AnimatePresence>
  )
}
