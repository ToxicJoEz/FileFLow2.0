import React, { useEffect, useId, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AnimatePresence, motion, useMotionValue, useReducedMotion, useSpring, useTransform } from 'framer-motion';
import { AlertCircle, ArrowRight, Eye, EyeOff, Info, Lock, Mail, Search, User } from 'lucide-react';
import { useFormik } from 'formik';
import { z } from 'zod';
import { withZodSchema } from 'formik-validator-zod';
import { useAuthStore } from '../store/useAuthStore';
import { useGoogleLogin } from '@react-oauth/google';
import Loader from '../components/Loader';

const loginSchema = z.object({
  email: z.string().email('Please enter a valid email'),
  password: z.string().min(1, 'Password is required'),
});

const registerSchema = z.object({
  name: z.string().min(2, 'Name is required'),
  email: z.string().email('Please enter a valid email'),
  password: z.string().min(6, 'Password must be at least 6 characters'),
});

const EASE = [0.16, 1, 0.3, 1];

/* ── Left side: a field of files that drifts with the pointer while a search finds matches ── */
const FILES = [
  { name: 'Invoice_2026_Q3.pdf', kind: 'PDF', x: 6, y: 8, d: 0.9, tags: ['invoice', 'payment'] },
  { name: 'Supplier contract.docx', kind: 'DOCX', x: 52, y: 2, d: 0.55, tags: ['contract', 'payment'] },
  { name: 'Site survey notes.txt', kind: 'TXT', x: 30, y: 30, d: 1.25, tags: ['survey'] },
  { name: 'Budget forecast.xlsx', kind: 'XLSX', x: 62, y: 38, d: 0.75, tags: ['forecast', 'payment'] },
  { name: 'Scanned receipt.png', kind: 'OCR', x: 2, y: 56, d: 0.6, tags: ['invoice', 'receipt'] },
  { name: 'Meeting minutes.md', kind: 'MD', x: 40, y: 64, d: 1.05, tags: ['contract', 'survey'] },
  { name: 'Late fee policy.pdf', kind: 'PDF', x: 70, y: 74, d: 0.85, tags: ['payment', 'invoice'] },
];
const QUERIES = ['invoice', 'payment', 'contract', 'survey'];

function FileCard({ file, mx, my, hit }) {
  const x = useTransform(mx, (v) => v * 22 * file.d);
  const y = useTransform(my, (v) => v * 16 * file.d);
  return (
    <motion.div
      className={`lg-file${hit ? ' is-hit' : ''}`}
      style={{ left: `${file.x}%`, top: `${file.y}%`, x, y, zIndex: Math.round(file.d * 10) }}
    >
      <span className={`lg-file__kind lg-file__kind--${file.kind.toLowerCase()}`}>{file.kind}</span>
      <span className="lg-file__name">{file.name}</span>
      <span className="lg-file__lines" aria-hidden="true"><i /><i /><i /></span>
    </motion.div>
  );
}

function FileField() {
  const reduce = useReducedMotion();
  const ref = useRef(null);
  const rawX = useMotionValue(0);
  const rawY = useMotionValue(0);
  const mx = useSpring(rawX, { stiffness: 60, damping: 18 });
  const my = useSpring(rawY, { stiffness: 60, damping: 18 });
  const [qi, setQi] = useState(0);
  const [typed, setTyped] = useState(reduce ? QUERIES[0] : '');

  // Type each query, hold, then move on
  useEffect(() => {
    if (reduce) return undefined;
    const word = QUERIES[qi];
    let i = 0;
    let t;
    const step = () => {
      i += 1;
      setTyped(word.slice(0, i));
      if (i < word.length) t = setTimeout(step, 85);
      else t = setTimeout(() => setQi((n) => (n + 1) % QUERIES.length), 2600);
    };
    setTyped('');
    t = setTimeout(step, 450);
    return () => clearTimeout(t);
  }, [qi, reduce]);

  useEffect(() => {
    if (reduce) return undefined;
    const el = ref.current?.closest('.auth-left');
    if (!el) return undefined;
    const move = (e) => {
      const r = el.getBoundingClientRect();
      rawX.set((e.clientX - r.left) / r.width - 0.5);
      rawY.set((e.clientY - r.top) / r.height - 0.5);
    };
    const leave = () => { rawX.set(0); rawY.set(0); };
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerleave', leave);
    return () => { el.removeEventListener('pointermove', move); el.removeEventListener('pointerleave', leave); };
  }, [reduce, rawX, rawY]);

  const done = typed === QUERIES[qi];
  const hits = done ? FILES.filter((f) => f.tags.includes(QUERIES[qi])).length : 0;

  return (
    <div className="lg-field" ref={ref} aria-hidden="true">
      <div className="lg-field__bar">
        <Search size={15} />
        <span className="lg-field__query">{typed}<span className="lg-field__caret" /></span>
        <AnimatePresence mode="wait">
          {done && (
            <motion.span
              key={qi}
              className="lg-field__count"
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.3, ease: EASE }}
            >
              {hits} matches
            </motion.span>
          )}
        </AnimatePresence>
      </div>
      <div className="lg-field__stage">
        {FILES.map((f) => (
          <FileCard key={f.name} file={f} mx={mx} my={my} hit={done && f.tags.includes(QUERIES[qi])} />
        ))}
      </div>
    </div>
  );
}

/* ── Right side helpers ── */
function Field({ id, label, icon: Icon, error, children, trailing }) {
  return (
    <div className={`lg-input${error ? ' has-error' : ''}`}>
      <label htmlFor={id}>{label}</label>
      <div className="lg-input__box">
        <Icon size={16} className="lg-input__icon" aria-hidden="true" />
        {children}
        {trailing}
      </div>
      <AnimatePresence initial={false}>
        {error && (
          <motion.p
            id={`${id}-error`}
            className="lg-input__error"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.22, ease: EASE }}
          >
            {error}
          </motion.p>
        )}
      </AnimatePresence>
    </div>
  );
}

function strength(pw) {
  if (!pw) return 0;
  let s = 0;
  if (pw.length >= 6) s += 1;
  if (pw.length >= 10) s += 1;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s += 1;
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) s += 1;
  return s;
}
const STRENGTH_LABEL = ['', 'Weak', 'Okay', 'Good', 'Strong'];

export default function Login() {
  const navigate = useNavigate();
  const reduce = useReducedMotion();
  const uid = useId();
  const [isRegistering, setIsRegistering] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [capsOn, setCapsOn] = useState(false);
  const [forgotOpen, setForgotOpen] = useState(false);
  const [formError, setFormError] = useState('');
  const { loginUser, registerUser, loginWithGoogle, isLoading } = useAuthStore();

  const handleGoogleLogin = useGoogleLogin({
    onSuccess: async (tokenResponse) => {
      setFormError('');
      const res = await loginWithGoogle(tokenResponse.access_token);
      if (res.success) navigate('/dashboard');
      else setFormError(res.message);
    },
    onError: () => setFormError('Google sign-in did not finish. Please try again.'),
  });

  const formik = useFormik({
    initialValues: { name: '', email: '', password: '' },
    validate: withZodSchema(isRegistering ? registerSchema : loginSchema),
    onSubmit: async (values) => {
      setFormError('');
      const res = isRegistering
        ? await registerUser({ name: values.name, email: values.email, password: values.password })
        : await loginUser({ email: values.email, password: values.password });
      if (res.success) navigate('/dashboard');
      else setFormError(res.message || 'Something went wrong. Please try again.');
    },
  });

  const switchMode = (register) => {
    if (register === isRegistering) return;
    setIsRegistering(register);
    setFormError('');
    setForgotOpen(false);
    formik.setTouched({}, false);
    formik.setErrors({});
  };

  const err = (k) => (formik.touched[k] && formik.errors[k]) || '';
  const pwScore = strength(formik.values.password);
  const capsCheck = (e) => setCapsOn(!!e.getModifierState?.('CapsLock'));
  const ids = { name: `${uid}-name`, email: `${uid}-email`, password: `${uid}-pw` };
  const titleMotion = reduce
    ? {}
    : { initial: { y: '105%' }, animate: { y: 0 }, exit: { y: '-105%' }, transition: { duration: 0.6, ease: EASE } };

  return (
    <div className="auth-wrap">
      <section className="auth-left" aria-label="About your FileFlow account">
        <div className="auth-left__copy">
          <p className="auth-kicker"><span className="auth-kicker__dot" />Your FileFlow account</p>
          <h1 className="auth-title">
            <span className="auth-title__mask">
              <AnimatePresence mode="wait" initial={false}>
                <motion.span key={isRegistering ? 'r1' : 'l1'} className="auth-title__line" {...titleMotion}>
                  {isRegistering ? 'Find anything,' : 'Welcome back.'}
                </motion.span>
              </AnimatePresence>
            </span>
            <span className="auth-title__mask">
              <AnimatePresence mode="wait" initial={false}>
                <motion.span key={isRegistering ? 'r2' : 'l2'} className="auth-title__line auth-title__line--gold" {...titleMotion}>
                  {isRegistering ? 'starting today.' : 'Right where you left off.'}
                </motion.span>
              </AnimatePresence>
            </span>
          </h1>
          <p className="auth-lead">
            One account for the desktop app and this site. Your search activity, streaks, achievements and beta
            updates all live here.
          </p>
        </div>
        <FileField />
        <ul className="auth-points">
          <li><strong>30+</strong> file types searched</li>
          <li><strong>3</strong> ways to search</li>
          <li><strong>33</strong> achievements to earn</li>
        </ul>
      </section>

      <section className="auth-right">
        <motion.div
          className="auth-card"
          layout={!reduce}
          transition={{ layout: { duration: 0.45, ease: EASE } }}
        >
          <div className="auth-switch" role="tablist" aria-label="Sign in or create an account">
            {[['Sign in', false], ['Create account', true]].map(([label, reg]) => (
              <button
                key={label}
                type="button"
                role="tab"
                aria-selected={isRegistering === reg}
                className={`auth-switch__tab${isRegistering === reg ? ' is-active' : ''}`}
                onClick={() => switchMode(reg)}
              >
                {isRegistering === reg && (
                  <motion.span layoutId="auth-switch-pill" className="auth-switch__pill" transition={{ duration: 0.4, ease: EASE }} />
                )}
                <span>{label}</span>
              </button>
            ))}
          </div>

          <motion.div layout={!reduce ? 'position' : false}>
            <h2 className="auth-card__title">{isRegistering ? 'Create your account' : 'Sign in to FileFlow'}</h2>
            <p className="auth-card__sub">
              {isRegistering ? 'Free during the beta. It takes under a minute.' : 'Use the same account as the desktop app.'}
            </p>
          </motion.div>

          <motion.button layout={!reduce ? 'position' : false} type="button" className="oauth-btn" onClick={() => handleGoogleLogin()}>
            <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true">
              <path d="M17.1 9.2c0-.6-.1-1.2-.2-1.7H9v3.3h4.6c-.2 1-.8 1.9-1.7 2.4v2h2.7c1.6-1.5 2.5-3.7 2.5-6z" fill="#4285F4" />
              <path d="M9 18c2.3 0 4.2-.8 5.6-2.1l-2.7-2c-.8.5-1.7.8-2.9.8-2.2 0-4.1-1.5-4.8-3.6H1.4v2.1C2.9 15.9 5.8 18 9 18z" fill="#34A853" />
              <path d="M4.2 11.1C4 10.5 3.9 9.8 3.9 9s.1-1.5.3-2.1V4.8H1.4C.8 6 .5 7.5.5 9s.3 3 .9 4.2l2.8-2.1z" fill="#FBBC05" />
              <path d="M9 3.6c1.2 0 2.3.4 3.2 1.3l2.4-2.4C13.2.8 11.3 0 9 0 5.8 0 2.9 2.1 1.4 5.1l2.8 2.1C4.9 5.1 6.8 3.6 9 3.6z" fill="#EA4335" />
            </svg>
            Continue with Google
          </motion.button>

          <motion.div layout={!reduce ? 'position' : false} className="divider-or"><span>or use your email</span></motion.div>

          <form onSubmit={formik.handleSubmit} noValidate>
            <AnimatePresence initial={false}>
              {isRegistering && (
                <motion.div
                  key="name"
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  transition={{ duration: 0.4, ease: EASE }}
                  style={{ overflow: 'hidden' }}
                >
                  <Field id={ids.name} label="Name" icon={User} error={err('name')}>
                    <input
                      id={ids.name}
                      type="text"
                      name="name"
                      autoComplete="name"
                      className="input"
                      placeholder="Alex Morgan"
                      aria-invalid={!!err('name')}
                      aria-describedby={err('name') ? `${ids.name}-error` : undefined}
                      value={formik.values.name}
                      onChange={formik.handleChange}
                      onBlur={formik.handleBlur}
                    />
                  </Field>
                </motion.div>
              )}
            </AnimatePresence>

            <motion.div layout={!reduce ? 'position' : false}>
              <Field id={ids.email} label="Email" icon={Mail} error={err('email')}>
                <input
                  id={ids.email}
                  type="email"
                  name="email"
                  autoComplete="email"
                  inputMode="email"
                  className="input"
                  placeholder="alex@company.com"
                  aria-invalid={!!err('email')}
                  aria-describedby={err('email') ? `${ids.email}-error` : undefined}
                  value={formik.values.email}
                  onChange={formik.handleChange}
                  onBlur={formik.handleBlur}
                />
              </Field>

              <Field
                id={ids.password}
                label="Password"
                icon={Lock}
                error={err('password')}
                trailing={(
                  <button
                    type="button"
                    className="lg-input__reveal"
                    onClick={() => setShowPw((v) => !v)}
                    aria-label={showPw ? 'Hide password' : 'Show password'}
                    aria-pressed={showPw}
                  >
                    {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                )}
              >
                <input
                  id={ids.password}
                  type={showPw ? 'text' : 'password'}
                  name="password"
                  autoComplete={isRegistering ? 'new-password' : 'current-password'}
                  className="input"
                  placeholder={isRegistering ? 'At least 6 characters' : 'Your password'}
                  aria-invalid={!!err('password')}
                  aria-describedby={err('password') ? `${ids.password}-error` : undefined}
                  value={formik.values.password}
                  onChange={formik.handleChange}
                  onBlur={(e) => { formik.handleBlur(e); setCapsOn(false); }}
                  onKeyUp={capsCheck}
                  onKeyDown={capsCheck}
                />
              </Field>

              <AnimatePresence initial={false}>
                {capsOn && (
                  <motion.p
                    className="lg-hint lg-hint--warn"
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: 'auto' }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.22, ease: EASE }}
                  >
                    <AlertCircle size={14} aria-hidden="true" /> Caps Lock is on
                  </motion.p>
                )}
              </AnimatePresence>

              <AnimatePresence initial={false}>
                {isRegistering && formik.values.password && (
                  <motion.div
                    className="lg-strength"
                    data-score={pwScore}
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: 'auto' }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.3, ease: EASE }}
                  >
                    <div className="lg-strength__bars" aria-hidden="true">
                      {[1, 2, 3, 4].map((n) => <i key={n} className={n <= pwScore ? 'on' : ''} />)}
                    </div>
                    <span aria-live="polite">Password strength: {STRENGTH_LABEL[pwScore] || 'Weak'}</span>
                  </motion.div>
                )}
              </AnimatePresence>

              {!isRegistering && (
                <div className="lg-forgot">
                  <button
                    type="button"
                    className="lg-link"
                    aria-expanded={forgotOpen}
                    onClick={() => setForgotOpen((v) => !v)}
                  >
                    Forgot password?
                  </button>
                </div>
              )}
              <AnimatePresence initial={false}>
                {forgotOpen && !isRegistering && (
                  <motion.div
                    className="lg-note"
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: 'auto' }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.3, ease: EASE }}
                  >
                    <div className="lg-note__inner">
                      <Info size={15} aria-hidden="true" />
                      <p>
                        Password reset by email isn't ready yet. If you signed up with Google, use
                        <strong> Continue with Google</strong>. Otherwise <Link to="/contact">contact us</Link> and we'll reset it for you.
                      </p>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

              <AnimatePresence>
                {formError && (
                  <motion.div
                    key={formError}
                    role="alert"
                    className="lg-error"
                    initial={reduce ? { opacity: 0 } : { opacity: 0, x: -8 }}
                    animate={reduce ? { opacity: 1 } : { opacity: 1, x: [-8, 6, -3, 0] }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.4, ease: EASE }}
                  >
                    <AlertCircle size={16} aria-hidden="true" />
                    <span>{formError}</span>
                  </motion.div>
                )}
              </AnimatePresence>

              <button disabled={isLoading} type="submit" className="btn-primary btn-lg lg-submit">
                {isLoading ? <><Loader size="sm" inline />{isRegistering ? 'Creating account…' : 'Signing in…'}</> : (
                  <>
                    {isRegistering ? 'Create account' : 'Sign in'}
                    <ArrowRight size={17} aria-hidden="true" className="lg-submit__arrow" />
                  </>
                )}
              </button>

              {isRegistering && (
                <p className="lg-legal">
                  By creating an account you agree to the <Link to="/terms">Terms</Link> and <Link to="/privacy">Privacy policy</Link>.
                </p>
              )}
            </motion.div>
          </form>
        </motion.div>
      </section>
    </div>
  );
}
