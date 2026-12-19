import React, { useEffect, useState } from 'react';
import { NavLink, Link, useLocation } from 'react-router-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Home, Info, CreditCard, Map, Newspaper, MessagesSquare, Mail, Menu, X, LayoutDashboard } from 'lucide-react';
import { useAuthStore } from '../store/useAuthStore';
import { avatarUrl } from '../utils/avatarUrl';

const NAV_LINKS = [
  { href: '/', label: 'Home', icon: Home },
  { href: '/about', label: 'About', icon: Info },
  { href: '/pricing', label: 'Pricing', icon: CreditCard },
  { href: '/roadmap', label: 'Roadmap', icon: Map },
  { href: '/blog', label: 'Blog', icon: Newspaper },
  { href: '/community', label: 'Community', icon: MessagesSquare },
  { href: '/contact', label: 'Contact', icon: Mail },
];

const isActivePath = (pathname, href) => (href === '/' ? pathname === '/' : pathname === href || pathname.startsWith(`${href}/`));

const getInitials = (name) => {
  if (!name) return 'U';
  return name.split(' ').map((n) => n[0]).join('').substring(0, 2).toUpperCase();
};

// The FileFlow mark from the app's top ribbon: three slanted bars + "FileFlow." with a gold dot.
export function BrandMark({ className = '' }) {
  return (
    <span className={`brand ${className}`}>
      <span className="brand__symbol" aria-hidden="true"><i /><i /><i /></span>
      <span className="brand__name">FileFlow<span className="brand__dot">.</span></span>
    </span>
  );
}

// Top bar, built like the desktop app's ribbon: brand, the pages in one grouped bar with a
// sliding deep-purple highlight, and the account button on the right.
export default function Navbar() {
  const [isOpen, setIsOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const location = useLocation();
  const reduced = useReducedMotion();
  const { isAuthenticated, user, isCheckingAuth } = useAuthStore();

  // Close the phone menu on page change and with Escape; stop the page scrolling behind it.
  useEffect(() => { setIsOpen(false); }, [location.pathname]);
  useEffect(() => {
    if (!isOpen) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') setIsOpen(false); };
    document.addEventListener('keydown', onKey);
    document.body.style.overflow = 'hidden';
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = ''; };
  }, [isOpen]);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const pill = reduced ? { duration: 0 } : { type: 'spring', stiffness: 420, damping: 36 };

  const account = isCheckingAuth ? (
    <span className="nav-account nav-account--loading" aria-hidden="true"><span /><span /></span>
  ) : isAuthenticated ? (
    <Link to="/dashboard" className="nav-profile" aria-label="Open your dashboard">
      <span className="nav-profile__avatar">
        {user?.hasAvatar
          ? <img src={avatarUrl(user._id, user.avatarVersion || 0)} alt="" />
          : <span>{getInitials(user?.name)}</span>}
      </span>
      <span className="nav-profile__copy">
        <span className="nav-profile__name">{user?.name || 'Your account'}</span>
        <span className="nav-profile__hint">Dashboard</span>
      </span>
    </Link>
  ) : (
    <span className="nav-account">
      <Link to="/login" className="nav-signin">Sign in</Link>
      <Link to="/beta" className="btn-primary nav-cta">Join the beta</Link>
    </span>
  );

  return (
    <>
      <header className={`nav${scrolled ? ' is-scrolled' : ''}`}>
        <div className="nav__workspace">
          <Link to="/" className="nav-logo" aria-label="FileFlow home"><BrandMark /></Link>
          <nav className="nav-links" aria-label="Main navigation">
            {NAV_LINKS.map(({ href, label, icon: Icon }) => {
              const active = isActivePath(location.pathname, href);
              return (
                <NavLink key={href} to={href} end={href === '/'} className={`nav-link${active ? ' is-active' : ''}`} aria-current={active ? 'page' : undefined}>
                  {active && <motion.span layoutId="nav-pill" className="nav-link__pill" transition={pill} />}
                  <Icon size={16} className="nav-link__icon" aria-hidden="true" />
                  <span className="nav-link__label">{label}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>
        <div className="nav-actions">
          {account}
          <button
            type="button"
            className="nav-hamburger"
            onClick={() => setIsOpen((v) => !v)}
            aria-expanded={isOpen}
            aria-controls="nav-mobile-menu"
            aria-label={isOpen ? 'Close menu' : 'Open menu'}
          >
            {isOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </header>

      <AnimatePresence>
        {isOpen && (
          <>
            <motion.div
              className="nav-mobile-scrim"
              onClick={() => setIsOpen(false)}
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
            />
            <motion.nav
              id="nav-mobile-menu"
              className="nav-mobile-menu"
              aria-label="Main navigation"
              initial={reduced ? false : { opacity: 0, y: -10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -10 }}
              transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}
            >
              {NAV_LINKS.map(({ href, label, icon: Icon }) => {
                const active = isActivePath(location.pathname, href);
                return (
                  <NavLink key={href} to={href} end={href === '/'} className={active ? 'is-active' : ''} aria-current={active ? 'page' : undefined}>
                    <Icon size={18} aria-hidden="true" />{label}
                  </NavLink>
                );
              })}
              <div className="nav-mobile-divider" />
              {isAuthenticated ? (
                <Link to="/dashboard" className="nav-mobile-strong"><LayoutDashboard size={18} aria-hidden="true" />Dashboard</Link>
              ) : (
                <div className="nav-mobile-actions">
                  <Link to="/login" className="btn-ghost">Sign in</Link>
                  <Link to="/beta" className="btn-primary">Join the beta</Link>
                </div>
              )}
            </motion.nav>
          </>
        )}
      </AnimatePresence>
    </>
  );
}
