import React, { useState } from 'react';
import { useAuthStore } from '../store/useAuthStore';
import { motion, AnimatePresence } from 'framer-motion';
import { Loader2, Eye, EyeOff, Search } from 'lucide-react';
import logoHorizontal from '../assets/logo_horizontal.png';

const EASE = [0.16, 1, 0.3, 1];

// The left-hand "product shot": a small stack of documents with a search hit, drawn in CSS.
function Showcase() {
  return (
    <div className="login__stage" aria-hidden="true">
      <div className="login__doc login__doc--back">
        <span className="login__doc-tag login__doc-tag--xlsx">XLSX</span>
        <div className="login__doc-grid">{Array.from({ length: 12 }, (_, i) => <i key={i} />)}</div>
      </div>
      <div className="login__doc login__doc--mid">
        <span className="login__doc-tag login__doc-tag--docx">DOCX</span>
        <i className="login__line" style={{ width: '82%' }} />
        <i className="login__line" style={{ width: '64%' }} />
        <i className="login__line" style={{ width: '74%' }} />
        <i className="login__line" style={{ width: '48%' }} />
      </div>
      <div className="login__doc login__doc--front">
        <span className="login__doc-tag login__doc-tag--pdf">PDF</span>
        <i className="login__line" style={{ width: '70%' }} />
        <i className="login__line" style={{ width: '88%' }} />
        <p className="login__doc-hit">Total due on <mark>invoice</mark> #2041</p>
        <i className="login__line" style={{ width: '60%' }} />
        <i className="login__line" style={{ width: '78%' }} />
        <i className="login__line" style={{ width: '42%' }} />
      </div>
      <div className="login__query">
        <Search size={15} />
        <span>invoice</span>
        <em>3 files</em>
      </div>
      <div className="login__floor" />
    </div>
  );
}

export default function Login() {
  const [mode, setMode] = useState('login'); // 'login' | 'register'
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');

  const loginUser = useAuthStore((state) => state.loginUser);
  const registerUser = useAuthStore((state) => state.registerUser);
  const loginWithGoogle = useAuthStore((state) => state.loginWithGoogle);
  const isLoading = useAuthStore((state) => state.isLoading);
  const isGoogleWaiting = useAuthStore((state) => state.isGoogleWaiting);
  const cancelGoogleLogin = useAuthStore((state) => state.cancelGoogleLogin);
  // The card waits until this screen has been built and starts fading in.
  const shown = useAuthStore((state) => state.shownScreen === 'signed-out');

  const registering = mode === 'register';

  const switchMode = () => {
    setError('');
    setMode(registering ? 'login' : 'register');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    const res = registering
      ? await registerUser({ name: name.trim(), email: email.trim(), password })
      : await loginUser({ email: email.trim(), password });
    if (!res.success) setError(res.message);
  };

  const handleGoogleLogin = async () => {
    setError('');
    const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID;
    if (!clientId) {
      setError('Google Client ID is missing in environment variables.');
      return;
    }
    const res = await loginWithGoogle(clientId);
    // A cancelled attempt just returns to the normal login screen, no error needed.
    if (!res.success && !res.cancelled) setError(res.message);
  };

  const handleGoogleCancel = () => {
    setError('');
    cancelGoogleLogin();
  };

  return (
    <div className="login">
      {/* The dark grid background behind this screen is the app-wide one (see App.jsx). */}
      <motion.main
        // Rises in softly while the startup ring fades. Opacity and a transform string only,
        // so the browser's compositor runs it and it stays smooth while the page settles.
        initial={{ opacity: 0, transform: 'translateY(18px) scale(0.97)' }}
        animate={shown ? { opacity: 1, transform: 'translateY(0px) scale(1)' } : { opacity: 0, transform: 'translateY(18px) scale(0.97)' }}
        transition={{ duration: 0.95, delay: 0.1, ease: EASE }}
        className="login__card"
      >
        {/* Left: brand visual */}
        <section className="login__showcase">
          <img src={logoHorizontal} alt="FileFlow" className="login__logo" />
          <motion.div
            initial={{ opacity: 0, transform: 'translateY(16px)' }}
            animate={shown ? { opacity: 1, transform: 'translateY(0px)' } : { opacity: 0, transform: 'translateY(16px)' }}
            transition={{ duration: 1.1, delay: 0.35, ease: EASE }}
            className="login__stage-wrap"
          >
            <Showcase />
          </motion.div>
          <div className="login__caption">
            <h2>Find anything in your files.</h2>
            <p>PDFs, Word, Excel and scans, searched right on your PC.</p>
          </div>
        </section>

        {/* Right: form */}
        <section className="login__panel">
          <div className="login__form-wrap">
            <img src={logoHorizontal} alt="FileFlow" className="login__logo login__logo--compact" />
            <AnimatePresence mode="wait" initial={false}>
              <motion.h1
                key={mode}
                initial={{ opacity: 0, transform: 'translateY(8px)' }}
                animate={{ opacity: 1, transform: 'translateY(0px)' }}
                exit={{ opacity: 0, transform: 'translateY(-8px)' }}
                transition={{ duration: 0.25, ease: EASE }}
                className="login__title"
              >
                {registering ? 'Create your account' : 'Welcome back…'}
              </motion.h1>
            </AnimatePresence>

            <form onSubmit={handleSubmit} className="login__form" noValidate={false}>
              <AnimatePresence initial={false}>
                {registering && (
                  <motion.div
                    key="name"
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: 'auto' }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.25, ease: EASE }}
                    className="login__collapse"
                  >
                    <input
                      type="text"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      className="login__input"
                      placeholder="Your name"
                      aria-label="Name"
                      autoComplete="name"
                      minLength={2}
                      required
                    />
                  </motion.div>
                )}
              </AnimatePresence>

              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="login__input"
                placeholder="Email"
                aria-label="Email address"
                autoComplete="email"
                required
              />

              <div className="login__password">
                <input
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="login__input"
                  placeholder={registering ? 'Password (6+ characters)' : 'Password'}
                  aria-label="Password"
                  autoComplete={registering ? 'new-password' : 'current-password'}
                  minLength={registering ? 6 : undefined}
                  required
                />
                <button
                  type="button"
                  className="login__reveal"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>

              <AnimatePresence>
                {error && (
                  <motion.div
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: 'auto' }}
                    exit={{ opacity: 0, height: 0 }}
                    className="login__error"
                    role="alert"
                  >
                    {error}
                  </motion.div>
                )}
              </AnimatePresence>

              <button type="submit" disabled={isLoading} className="login__primary">
                {isLoading ? <Loader2 className="animate-spin" size={19} /> : registering ? 'Create account' : 'Sign in'}
              </button>
            </form>

            <div className="login__divider"><span>OR</span></div>

            <button type="button" onClick={handleGoogleLogin} disabled={isLoading} className="login__secondary">
              <svg viewBox="0 0 24 24" width="18" height="18" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
                <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
                <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
                <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05"/>
                <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
              </svg>
              {isGoogleWaiting ? 'Waiting for Google sign-in…' : 'Continue with Google'}
              {isGoogleWaiting && <Loader2 className="animate-spin" size={17} />}
            </button>

            <AnimatePresence initial={false}>
              {isGoogleWaiting && (
                <motion.p
                  key="google-waiting"
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  transition={{ duration: 0.25, ease: EASE }}
                  className="login__waiting"
                  role="status"
                >
                  Finish signing in in your browser.{' '}
                  <button type="button" onClick={handleGoogleCancel}>Cancel</button>
                </motion.p>
              )}
            </AnimatePresence>

            <p className="login__switch">
              {registering ? 'Already have an account?' : 'New to FileFlow?'}{' '}
              <button type="button" onClick={switchMode} disabled={isLoading}>
                {registering ? 'Log in' : 'Sign up for an account'}
              </button>
            </p>
          </div>
        </section>
      </motion.main>
    </div>
  );
}
