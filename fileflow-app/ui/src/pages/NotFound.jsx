import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { ArrowLeft, Compass, Home } from 'lucide-react';

export default function NotFound() {
  const navigate = useNavigate();
  return (
    <div className="min-h-screen flex flex-col items-center justify-center not-found">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
        className="ui-panel not-found__card"
        role="main"
      >
        <span className="not-found__icon-wrapper" aria-hidden="true">
          <Compass size={26} />
        </span>
        <p className="not-found__code">404</p>
        <h1 className="not-found__title">This page doesn't exist</h1>
        <p className="not-found__text">The link may be old, or the page moved. Your files and settings are fine.</p>
        <div className="not-found__actions">
          <button type="button" className="ui-button ui-button--ghost" onClick={() => navigate(-1)}>
            <ArrowLeft size={15} /> Go back
          </button>
          <Link to="/" className="ui-button ui-button--gold">
            <Home size={15} /> Home
          </Link>
        </div>
      </motion.div>
    </div>
  );
}
