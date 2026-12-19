import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { BrandMark } from './Navbar';

const COLUMNS = [
  { title: 'Product', links: [['/', 'Home'], ['/about', 'About'], ['/screenshots', 'Screenshots'], ['/pricing', 'Pricing'], ['/roadmap', 'Roadmap'], ['/changelog', 'Changelog']] },
  { title: 'Community', links: [['/community', 'Forum'], ['/blog', 'Blog'], ['/dashboard/achievements', 'Achievements'], ['/contact', 'Contact']] },
  { title: 'Legal', links: [['/terms', 'Terms of Service'], ['/privacy', 'Privacy Policy']] },
];

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="footer-grid">
        <div className="footer-brand">
          <Link to="/" className="nav-logo" aria-label="FileFlow home"><BrandMark /></Link>
          <p>Your all-in-one file management platform. Fast. Smart. Simple. Search inside every document instantly.</p>
          <div className="footer-tags">
            <span className="tag green">v0.9.4 Beta</span>
            <span className="tag">Windows 10/11</span>
          </div>
          <Link to="/beta" className="btn-primary footer-cta">Join the beta <ArrowRight size={16} /></Link>
        </div>
        {COLUMNS.map((col) => (
          <nav className="footer-col" key={col.title} aria-label={col.title}>
            <h2>{col.title}</h2>
            <ul>
              {col.links.map(([to, label]) => <li key={to}><Link to={to}>{label}</Link></li>)}
            </ul>
          </nav>
        ))}
      </div>
      <div className="footer-bottom">
        <p>© {new Date().getFullYear()} FileFlow. All rights reserved.</p>
        <p>Built with care · Windows desktop app</p>
      </div>
    </footer>
  );
}
