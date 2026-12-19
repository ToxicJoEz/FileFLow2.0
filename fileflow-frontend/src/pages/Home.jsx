import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Download, ArrowRight, Check, FolderOpen, MousePointerClick, Keyboard } from 'lucide-react';
import { toast } from 'react-toastify';
import { subscribeNewsletter } from '../services/form.service';
import HeroDemo from '../components/home/HeroDemo';
import ScrollStory from '../components/home/ScrollStory';
import CountUp from '../components/home/CountUp';

const FORMATS = ['pdf', 'docx', 'xlsx', 'pptx', 'txt', 'csv', 'md', 'odt', 'doc', 'xls', 'ppt', 'rtf', 'epub', 'html', 'xml', 'json', 'eml', 'msg'];

const QUOTES = [
  { initials: 'SR', name: 'Sarah R.', role: 'Research Analyst', text: 'I have thousands of PDFs from years of research. FileFlow found the quote I was looking for in under a second.' },
  { initials: 'MK', name: 'Marcus K.', role: 'Legal Operations Lead', text: 'Being able to search contract language across 200+ agreements without opening a single file saves us hours every week.' },
  { initials: 'JL', name: 'Joelle L.', role: 'CFO, Fintech Startup', text: 'Our documents stay on our machines. That was the deal-maker for us.' },
];

const STEPS = [
  { icon: Download, title: 'Install', body: 'A 12 MB installer for Windows 10 and 11. Ready in under a minute.' },
  { icon: FolderOpen, title: 'Pick folders', body: 'Documents, Desktop, a network drive. Add as many as you like.' },
  { icon: Keyboard, title: 'Type', body: 'Results appear with the sentence around each hit.' },
  { icon: MousePointerClick, title: 'Open', body: 'Click a result to jump to the exact page.' },
];

function Quotes() {
  const [i, setI] = useState(0);
  const reduced = useReducedMotion();
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    if (reduced || paused) return undefined;
    const t = setTimeout(() => setI((n) => (n + 1) % QUOTES.length), 6500);
    return () => clearTimeout(t);
  }, [i, reduced, paused]);
  const q = QUOTES[i];
  return (
    <div className="quotes" onPointerEnter={() => setPaused(true)} onPointerLeave={() => setPaused(false)}>
      <div className="quotes__stage" aria-live="polite">
        <AnimatePresence mode="wait">
          <motion.blockquote
            key={i}
            initial={reduced ? false : { opacity: 0, y: 18, filter: 'blur(6px)' }}
            animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
            exit={{ opacity: 0, y: -10, filter: 'blur(4px)' }}
            transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
          >
            <p>“{q.text}”</p>
          </motion.blockquote>
        </AnimatePresence>
      </div>
      <div className="quotes__people" role="tablist" aria-label="Choose a quote">
        {QUOTES.map((p, n) => (
          <button key={p.name} type="button" role="tab" aria-selected={n === i} className={n === i ? 'is-active' : ''} onClick={() => setI(n)}>
            <span className="quotes__avatar">{p.initials}</span>
            <span><b>{p.name}</b><small>{p.role}</small></span>
            {n === i && !reduced && !paused && <span className="quotes__timer" />}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function Home() {
  const [email, setEmail] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleBetaSubmit = async () => {
    if (email && email.includes('@')) {
      setIsSubmitting(true);
      try {
        await subscribeNewsletter(email);
        toast.success("You're on the list!");
        setEmail('');
      } catch (error) {
        toast.error(error.response?.data?.message || 'Something went wrong');
      } finally {
        setIsSubmitting(false);
      }
    } else {
      toast.error('Please enter a valid email');
    }
  };

  return (
    <>
      <section className="hero">
        <div className="hero-copy">
          <p className="hero-kicker"><span className="hero-kicker__dot" />Public beta · Windows 10 &amp; 11</p>
          <h1 className="hero-title">
            <span className="hero-line"><span>Stop opening files.</span></span>
            <span className="hero-line"><span>Start finding <em>answers</em>.</span></span>
          </h1>
          <p className="hero-sub">FileFlow reads inside every document on your PC and points you to the exact sentence, in milliseconds. Try the demo: it is the same search box as in the app.</p>
          <div className="hero-actions">
            <Link to="/beta" className="btn-primary btn-lg"><Download size={18} strokeWidth={2.2} />Join the beta, free</Link>
            <Link to="/screenshots" className="hero-link">See it in action <ArrowRight size={16} /></Link>
          </div>
          <ul className="hero-note" aria-label="Good to know">
            <li><Check size={15} aria-hidden="true" />14-day trial</li>
            <li><Check size={15} aria-hidden="true" />No credit card</li>
            <li><Check size={15} aria-hidden="true" />12 MB download</li>
          </ul>
        </div>
        <div className="hero-demo"><HeroDemo /></div>
      </section>

      <div className="proof anim-fade-up">
        <div className="proof__item"><strong><CountUp to={50} suffix="ms" /></strong><span>average search</span></div>
        <div className="proof__item"><strong><CountUp to={30} suffix="+" /></strong><span>file formats</span></div>
        <div className="proof__item"><strong>3</strong><span>ways to search</span></div>
        <div className="proof__item"><strong><CountUp to={0} /></strong><span>documents uploaded</span></div>
      </div>

      <ScrollStory />

      <section className="formats section" aria-label="File formats">
        <div className="container formats__head anim-fade-up">
          <h2 className="section-title">Reads inside 30+ file types.</h2>
          <p className="section-desc">From old .doc files to today’s spreadsheets. If your team writes it, FileFlow can search it.</p>
        </div>
        <div className="marquee" aria-hidden="true">
          {[0, 1].map((row) => (
            <div key={row} className={`marquee__track${row ? ' marquee__track--rev' : ''}`}>
              {[...FORMATS, ...FORMATS].map((f, n) => <span key={`${f}-${n}`} className="marquee__chip">.{f}</span>)}
            </div>
          ))}
        </div>
      </section>

      <section className="steps section">
        <div className="container">
          <div className="steps__head anim-fade-up">
            <span className="section-label">Setup</span>
            <h2 className="section-title">From install to answer in about a minute.</h2>
          </div>
          <ol className="steps__list anim-fade-up">
            {STEPS.map(({ icon: Icon, title, body }, n) => (
              <li key={title} className="steps__item spot" style={{ '--n': n }}>
                <span className="steps__num">{String(n + 1).padStart(2, '0')}</span>
                <Icon size={20} className="steps__icon" />
                <h3>{title}</h3>
                <p>{body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="voices section">
        <div className="container">
          <span className="section-label anim-fade-up">From beta testers</span>
          <Quotes />
        </div>
      </section>

      <section className="cta-sec section">
        <div className="cta-card spot anim-fade-up">
          <h2 className="cta-title">Your files already have the answers.<br /><em>Let FileFlow find them.</em></h2>
          <p className="cta-sub">Join the beta. 14 days of Pro, free. Windows 10 and 11.</p>
          <form className="cta-form" onSubmit={(e) => { e.preventDefault(); handleBetaSubmit(); }}>
            <label htmlFor="cta-email" className="sr-only">Work email</label>
            <input id="cta-email" type="email" autoComplete="email" className="cta-input" placeholder="you@company.com" value={email} onChange={(e) => setEmail(e.target.value)} disabled={isSubmitting} />
            <button type="submit" className="btn-primary cta-btn" disabled={isSubmitting}>{isSubmitting ? 'Joining…' : <>Get early access <ArrowRight size={16} /></>}</button>
          </form>
        </div>
      </section>
    </>
  );
}
