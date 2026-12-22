import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { WifiOff, RefreshCw, XCircle } from 'lucide-react';
import { getPy } from '../utils/pywebview';

export default function NetworkOverlay() {
  const [isOnline, setIsOnline] = useState(navigator.onLine);
  const [isChecking, setIsChecking] = useState(false);

  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);

    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);

  const handleCheckConnection = () => {
    setIsChecking(true);
    // Fake a tiny delay for UX so they see it actually "checking"
    setTimeout(() => {
      setIsOnline(navigator.onLine);
      setIsChecking(false);
    }, 800);
  };

  const handleCloseApp = async () => {
    try {
      const py = await getPy();
      await py.close_app();
    } catch (err) {
      // Fallback if pywebview fails
      window.close();
    }
  };

  return (
    <AnimatePresence>
      {!isOnline && (
        <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 network-overlay">
          
          {/* Blurred Backdrop */}
          <motion.div 
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.3 }}
            className="absolute inset-0 network-overlay__backdrop"
          />

          {/* Modal Container */}
          <motion.div 
            initial={{ opacity: 0, scale: 0.95, y: 20 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 20 }}
            transition={{ duration: 0.4, type: "spring", bounce: 0.3 }}
            className="relative w-full max-w-md overflow-hidden network-overlay__modal"
          >
            {/* Top decorative gradient line */}
            <div className="absolute top-0 left-0 right-0 h-1 network-overlay__decorator" />

            <div className="flex flex-col items-center text-center network-overlay__content">
              
              {/* Icon Container with glowing effect */}
              <div className="relative mb-6">
                <div className="relative w-20 h-20 flex items-center justify-center network-overlay__icon-wrapper">
                  <WifiOff className="w-10 h-10 network-overlay__icon" />
                </div>
              </div>

              <h2 className="mb-3 network-overlay__title">Connection Lost</h2>
              <p className="mb-8 network-overlay__text">
                You’re offline. Reconnect to continue.
              </p>

              <div className="w-full flex flex-col gap-3">
                <button 
                  onClick={handleCheckConnection}
                  disabled={isChecking}
                  className="w-full flex items-center justify-center gap-2 network-overlay__btn-check"
                >
                  <RefreshCw size={16} className={isChecking ? "animate-spin" : ""} />
                  {isChecking ? "Checking..." : "Check Connection"}
                </button>
                
                <button 
                  onClick={handleCloseApp}
                  className="w-full flex items-center justify-center gap-2 network-overlay__btn-close"
                >
                  <XCircle size={16} />
                  Close Application
                </button>
              </div>

            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}
