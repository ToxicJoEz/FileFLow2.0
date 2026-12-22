import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  AtSign, Camera, CalendarDays, Check, CheckCircle2, ExternalLink, Eye, EyeOff, KeyRound, Link2, Loader2, Lock,
  Mail, MapPin, PenLine, Plus, ShieldCheck, Trash2, TriangleAlert, User as UserIcon, UserRound, X,
} from 'lucide-react';
import PageHeading from '../components/PageHeading';
import Modal from '../components/common/Modal';
import ImageCropperModal from '../components/ImageCropperModal';
import { useAuthStore } from '../store/useAuthStore';
import { getFlagFromLocation } from '../utils/flags';
import { compressImage } from '../utils/imageCompression';
import { SOCIALS, linkHref, shortLink } from '../components/profile/socials';

/*
 * Profile (redesigned 2026-12-04)
 *   Identity hero (photo, name, bio, facts, links) with a "profile strength" checklist on the right
 *   -> Public details | Social links side by side -> Email | Password | Delete account side by side.
 *   Narrow windows stack. Fields are always editable; a save bar slides in only when a card has changes.
 * The user comes from the auth store, so there is nothing to load and no skeleton.
 */

const EASE = [0.22, 1, 0.36, 1];
const containerVariants = { hidden: {}, visible: { transition: { staggerChildren: 0.07 } } };
const itemVariants = {
  hidden: { opacity: 0, transform: 'translateY(16px)' },
  visible: { opacity: 1, transform: 'translateY(0px)', transition: { duration: 0.6, ease: EASE }, transitionEnd: { transform: 'none' } },
};
const reveal = { initial: { opacity: 0, height: 0 }, animate: { opacity: 1, height: 'auto' }, exit: { opacity: 0, height: 0 }, transition: { duration: 0.32, ease: EASE } };

const BIO_MAX = 240;
const HANDLE_RULE = /^[a-z0-9_]{3,20}$/;
const EMAIL_RULE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const AVATAR_BASE = import.meta.env.PROD ? 'https://fileflow20-production.up.railway.app' : '';

const personalFrom = (user) => ({ name: user?.name || '', handle: user?.handle || '', location: user?.location || '', bio: user?.bio || '' });
const socialFrom = (user) => Object.fromEntries(SOCIALS.map(({ key }) => [key, user?.socialLinks?.[key] || '']));
const same = (a, b) => Object.keys(a).every((key) => (a[key] || '').trim() === (b[key] || '').trim());
const cleanHandle = (value) => value.toLowerCase().replace(/^@+/, '').replace(/[^a-z0-9_]/g, '').slice(0, 20);

// A success note fades away by itself; an error stays until the next try.
function useStatus() {
  const [status, setStatus] = useState(null);
  useEffect(() => {
    if (status?.type !== 'success') return undefined;
    const timer = setTimeout(() => setStatus(null), 4500);
    return () => clearTimeout(timer);
  }, [status]);
  return [status, setStatus];
}

function StatusNote({ status }) {
  return <AnimatePresence initial={false}>
    {status && <motion.p key={status.text} role={status.type === 'error' ? 'alert' : 'status'} className={`pf-status pf-status--${status.type}`}
      initial={{ opacity: 0, transform: 'translateY(4px)' }} animate={{ opacity: 1, transform: 'translateY(0px)' }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }}>
      {status.type === 'success' ? <CheckCircle2 size={15} aria-hidden="true"/> : <TriangleAlert size={15} aria-hidden="true"/>}{status.text}
    </motion.p>}
  </AnimatePresence>;
}

// Slides in under a card only while it has unsaved changes.
function SaveBar({ dirty, saving, canSave = true, onSave, onDiscard, note = 'You have unsaved changes' }) {
  return <AnimatePresence initial={false}>
    {dirty && <motion.div className="pf-savebar" {...reveal}>
      <div className="pf-savebar__inner">
        <span className="pf-savebar__note"><span className="pf-savebar__dot" aria-hidden="true"/>{note}</span>
        <button type="button" className="ui-button ui-button--ghost ui-button--sm" onClick={onDiscard} disabled={saving}>Discard</button>
        <button type="button" className="ui-button ui-button--gold ui-button--sm" onClick={onSave} disabled={saving || !canSave}>
          {saving ? <Loader2 size={14} className="animate-spin" aria-hidden="true"/> : <Check size={14} aria-hidden="true"/>}Save changes
        </button>
      </div>
    </motion.div>}
  </AnimatePresence>;
}

function CardHead({ icon: Icon, tone, title, text, children }) {
  return <header className="pf-card__head">
    <span className={`pf-card__icon pf-tone--${tone}`} aria-hidden="true"><Icon size={18}/></span>
    <div className="pf-card__titles"><h2>{title}</h2>{text && <p>{text}</p>}</div>
    {children}
  </header>;
}

function PasswordInput({ id, value, onChange, autoComplete, placeholder, invalid }) {
  const [shown, setShown] = useState(false);
  return <div className="pf-affix">
    <Lock size={15} className="pf-affix__lead" aria-hidden="true"/>
    <input id={id} type={shown ? 'text' : 'password'} className={`ui-input pf-input pf-input--lead pf-input--trail${invalid ? ' is-invalid' : ''}`} value={value}
      onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} placeholder={placeholder} aria-invalid={invalid || undefined}/>
    <button type="button" className="pf-affix__trail" onClick={() => setShown((s) => !s)} aria-label={shown ? 'Hide password' : 'Show password'} title={shown ? 'Hide' : 'Show'}>
      {shown ? <EyeOff size={16}/> : <Eye size={16}/>}
    </button>
  </div>;
}

// 0-4, from length and variety. Only a hint: the server accepts 6 characters or more.
function passwordScore(value) {
  if (!value) return 0;
  let score = value.length >= 6 ? 1 : 0;
  if (value.length >= 10) score += 1;
  if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score += 1;
  if (/\d/.test(value) && /[^A-Za-z0-9]/.test(value)) score += 1;
  return Math.min(4, value.length < 6 ? 0 : Math.max(1, score));
}
const SCORE_LABEL = ['Too short', 'Weak', 'Fair', 'Good', 'Strong'];

/* ── Identity hero ─────────────────────────────────────────────────────── */

function Avatar({ user, busy, onPick, onRemove }) {
  const initial = (user?.name || 'U').trim().charAt(0).toUpperCase();
  return <div className="pf-avatar">
    <button type="button" className="pf-avatar__pic" onClick={onPick} disabled={busy} aria-label="Change profile photo" title="Change photo">
      <span className="pf-avatar__ring" aria-hidden="true"/>
      <span className="pf-avatar__face">
        {user?.hasAvatar
          ? <img src={`${AVATAR_BASE}/api/users/${user._id}/avatar?v=${user.avatarVersion || 0}`} alt=""/>
          : <span className="pf-avatar__initial">{initial}</span>}
        <span className="pf-avatar__hover" aria-hidden="true"><Camera size={22}/>Change</span>
        {busy && <span className="pf-avatar__busy"><Loader2 size={26} className="animate-spin"/></span>}
      </span>
      <span className="pf-avatar__badge" aria-hidden="true"><Camera size={15}/></span>
    </button>
    {user?.hasAvatar
      ? <button type="button" className="pf-avatar__remove" onClick={onRemove} disabled={busy}><Trash2 size={13} aria-hidden="true"/>Remove photo</button>
      : <span className="pf-avatar__tip">PNG or JPG, cropped to a circle</span>}
  </div>;
}

function Strength({ items, onGo }) {
  const done = items.filter((item) => item.done).length;
  const pct = Math.round((done / items.length) * 100);
  const radius = 34;
  const length = 2 * Math.PI * radius;
  const complete = done === items.length;
  return <aside className={`pf-strength${complete ? ' is-complete' : ''}`} aria-label="Profile strength">
    <div className="pf-strength__top">
      <svg className="pf-strength__ring" viewBox="0 0 84 84" aria-hidden="true">
        <defs><linearGradient id="pf-ring" x1="0" y1="0" x2="1" y2="1"><stop className="pf-stop-a" offset="0"/><stop className="pf-stop-b" offset="1"/></linearGradient></defs>
        <circle cx="42" cy="42" r={radius} className="pf-strength__track"/>
        <circle cx="42" cy="42" r={radius} className="pf-strength__value" strokeDasharray={length} strokeDashoffset={length * (1 - pct / 100)}/>
      </svg>
      <span className="pf-strength__pct"><b>{pct}</b>%</span>
      <div className="pf-strength__copy">
        <b>{complete ? 'Profile complete' : 'Profile strength'}</b>
        <span>{complete ? 'Nice, people can see who you are.' : `${items.length - done} quick ${items.length - done === 1 ? 'step' : 'steps'} left`}</span>
      </div>
    </div>
    <ul className="pf-strength__list">
      {items.map((item) => <li key={item.key}>
        <button type="button" className={`pf-step${item.done ? ' is-done' : ''}`} onClick={() => onGo(item)} aria-label={item.done ? `${item.label}: done` : `${item.label}: add it`}>
          <span className="pf-step__mark" aria-hidden="true">{item.done ? <Check size={12} strokeWidth={3}/> : <Plus size={12} strokeWidth={3}/>}</span>
          <span className="pf-step__label">{item.label}</span>
          {!item.done && <span className="pf-step__go">Add</span>}
        </button>
      </li>)}
    </ul>
  </aside>;
}

function Hero({ user, avatarBusy, onPickAvatar, onRemoveAvatar, strength, onGo, goTo }) {
  const joined = user?.createdAt ? new Date(user.createdAt).toLocaleDateString('en-US', { month: 'long', year: 'numeric' }) : null;
  const flag = user?.location ? getFlagFromLocation(user.location) : null;
  const links = SOCIALS.filter(({ key }) => user?.socialLinks?.[key]);
  const isAdmin = user?.role === 'admin';
  return <section className="pf-hero" aria-label="Your profile">
    <Avatar user={user} busy={avatarBusy} onPick={onPickAvatar} onRemove={onRemoveAvatar}/>
    <div className="pf-hero__id">
      <div className="pf-hero__tags">
        {isAdmin
          ? <span className="ui-badge ui-badge--gold"><ShieldCheck size={13} aria-hidden="true"/>Admin</span>
          : <span className="ui-badge"><UserRound size={13} aria-hidden="true"/>Member</span>}
        <span className="pf-live"><span className="pf-live__dot" aria-hidden="true"/>Signed in</span>
      </div>
      <h2 className="pf-hero__name">{user?.name || 'Your name'}</h2>
      {user?.handle
        ? <p className="pf-hero__handle">@{user.handle}</p>
        : <button type="button" className="pf-hero__handle is-empty" onClick={() => goTo('pf-handle')}>Pick a handle</button>}
      <p className={`pf-hero__bio${user?.bio ? '' : ' is-empty'}`}>{user?.bio || 'Add a short bio so people know who you are and what you work on.'}</p>
      <div className="pf-hero__facts">
        {joined && <span><CalendarDays size={14} aria-hidden="true"/>Joined {joined}</span>}
        {user?.location
          ? <span>{flag ? <span className="pf-flag" aria-hidden="true">{flag}</span> : <MapPin size={14} aria-hidden="true"/>}{user.location}</span>
          : <button type="button" onClick={() => goTo('pf-location')}><MapPin size={14} aria-hidden="true"/>Add your location</button>}
      </div>
      <div className="pf-hero__links">
        {links.map(({ key, label, icon: Icon }) => <a key={key} className={`pf-social pf-brand--${key}`} href={linkHref(user.socialLinks[key])} target="_blank" rel="noreferrer" title={shortLink(user.socialLinks[key])}>
          <Icon className="pf-social__icon" aria-hidden="true"/>{label}<ExternalLink size={12} className="pf-social__out" aria-hidden="true"/>
        </a>)}
        <button type="button" className="pf-social pf-social--add" onClick={() => goTo('pf-social-first')}>
          <Plus size={14} aria-hidden="true"/>{links.length ? 'Edit links' : 'Add your links'}
        </button>
      </div>
    </div>
    <Strength items={strength} onGo={onGo}/>
  </section>;
}

/* ── Page ──────────────────────────────────────────────────────────────── */

export default function Profile() {
  const user = useAuthStore((s) => s.user);
  const updateProfile = useAuthStore((s) => s.updateProfile);
  const updateEmail = useAuthStore((s) => s.updateEmail);
  const updatePassword = useAuthStore((s) => s.updatePassword);
  const uploadAvatar = useAuthStore((s) => s.uploadAvatar);
  const deleteAvatar = useAuthStore((s) => s.deleteAvatar);
  const deleteAccount = useAuthStore((s) => s.deleteAccount);
  const location = useLocation();
  const reduced = useReducedMotion();
  const fileInputRef = useRef(null);

  const [cropImageSrc, setCropImageSrc] = useState(null);
  const [avatarBusy, setAvatarBusy] = useState(false);
  const [avatarStatus, setAvatarStatus] = useStatus();
  const [removeAvatarOpen, setRemoveAvatarOpen] = useState(false);

  // Public details
  const savedPersonal = useMemo(() => personalFrom(user), [user]);
  const [personal, setPersonal] = useState(savedPersonal);
  const [personalSaving, setPersonalSaving] = useState(false);
  const [personalStatus, setPersonalStatus] = useStatus();
  const personalDirty = !same(personal, savedPersonal);

  // Social links
  const savedSocial = useMemo(() => socialFrom(user), [user]);
  const [social, setSocial] = useState(savedSocial);
  const [socialSaving, setSocialSaving] = useState(false);
  const [socialStatus, setSocialStatus] = useStatus();
  const socialDirty = !same(social, savedSocial);

  // Fresh data from the server (another save, a session check) refreshes untouched cards.
  useEffect(() => { if (!personalDirty) setPersonal(savedPersonal); }, [savedPersonal]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!socialDirty) setSocial(savedSocial); }, [savedSocial]); // eslint-disable-line react-hooks/exhaustive-deps

  // Email
  const [emailOpen, setEmailOpen] = useState(false);
  const [emailForm, setEmailForm] = useState({ newEmail: '', currentPassword: '' });
  const [emailSaving, setEmailSaving] = useState(false);
  const [emailStatus, setEmailStatus] = useStatus();

  // Password
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [passwordForm, setPasswordForm] = useState({ currentPassword: '', newPassword: '', confirmPassword: '' });
  const [passwordSaving, setPasswordSaving] = useState(false);
  const [passwordStatus, setPasswordStatus] = useStatus();

  // Delete
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteWord, setDeleteWord] = useState('');
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState(null);

  // Scroll a card into view and give it a soft glow, so the eye lands on it.
  const flashTimer = useRef(null);
  const goTo = useCallback((id, focusSelector) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'center' });
    const card = el.closest('.pf-card') || el;
    card.classList.remove('is-flash');
    void card.offsetWidth;
    card.classList.add('is-flash');
    clearTimeout(flashTimer.current);
    flashTimer.current = setTimeout(() => card.classList.remove('is-flash'), 1700);
    const target = focusSelector ? el.querySelector(focusSelector) : (el.matches('input, textarea') ? el : null);
    if (target) setTimeout(() => target.focus({ preventScroll: true }), reduced ? 0 : 420);
  }, [reduced]);
  useEffect(() => () => clearTimeout(flashTimer.current), []);

  // Links such as /profile#password (Home's Ctrl+K list) open the matching card.
  useEffect(() => {
    const hash = location.hash.replace('#', '');
    if (!hash) return undefined;
    if (hash === 'password') setPasswordOpen(true);
    if (hash === 'email') setEmailOpen(true);
    const timer = setTimeout(() => goTo(hash === 'social' ? 'social' : hash), 350);
    return () => clearTimeout(timer);
  }, [location.hash, goTo]);

  /* Avatar */
  const pickAvatar = () => fileInputRef.current?.click();
  const handleAvatarSelect = (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!file.type.startsWith('image/')) { setAvatarStatus({ type: 'error', text: 'Please choose a picture file.' }); return; }
    const reader = new FileReader();
    reader.onload = () => setCropImageSrc(reader.result);
    reader.readAsDataURL(file);
  };
  const handleCropComplete = async (pixels) => {
    if (!cropImageSrc) return;
    const source = cropImageSrc;
    setCropImageSrc(null);
    setAvatarBusy(true);
    setAvatarStatus(null);
    try {
      const res = await uploadAvatar(await compressImage(source, pixels));
      setAvatarStatus(res.success ? { type: 'success', text: 'Photo updated.' } : { type: 'error', text: res.message });
    } catch {
      setAvatarStatus({ type: 'error', text: 'That picture could not be processed. Try another one.' });
    }
    setAvatarBusy(false);
  };
  const handleRemoveAvatar = async () => {
    setRemoveAvatarOpen(false);
    setAvatarBusy(true);
    const res = await deleteAvatar();
    setAvatarStatus(res.success ? { type: 'success', text: 'Photo removed.' } : { type: 'error', text: res.message || 'Could not remove the photo.' });
    setAvatarBusy(false);
  };

  /* Public details */
  const handleChanged = (personal.handle || '') !== (savedPersonal.handle || '');
  const handleInvalid = handleChanged && !HANDLE_RULE.test(personal.handle);
  const nameInvalid = !personal.name.trim();
  const savePersonal = async () => {
    if (nameInvalid || handleInvalid) return;
    setPersonalSaving(true);
    setPersonalStatus(null);
    const payload = { name: personal.name.trim(), location: personal.location.trim(), bio: personal.bio.trim() };
    if (handleChanged) payload.handle = personal.handle;
    const res = await updateProfile(payload);
    setPersonalSaving(false);
    setPersonalStatus(res.success ? { type: 'success', text: 'Public details saved.' } : { type: 'error', text: res.message });
  };

  /* Social links */
  const saveSocial = async () => {
    setSocialSaving(true);
    setSocialStatus(null);
    const socialLinks = Object.fromEntries(Object.entries(social).map(([k, v]) => [k, v.trim()]));
    const res = await updateProfile({ socialLinks });
    setSocialSaving(false);
    setSocialStatus(res.success ? { type: 'success', text: 'Links saved.' } : { type: 'error', text: res.message });
  };

  /* Email */
  const emailValid = EMAIL_RULE.test(emailForm.newEmail.trim());
  const emailSame = emailForm.newEmail.trim().toLowerCase() === (user?.email || '').toLowerCase();
  const closeEmail = () => { setEmailOpen(false); setEmailForm({ newEmail: '', currentPassword: '' }); };
  const saveEmail = async (e) => {
    e?.preventDefault();
    if (!emailValid || emailSame || !emailForm.currentPassword) return;
    setEmailSaving(true);
    setEmailStatus(null);
    const res = await updateEmail({ newEmail: emailForm.newEmail.trim(), currentPassword: emailForm.currentPassword });
    setEmailSaving(false);
    if (res.success) { closeEmail(); setEmailStatus({ type: 'success', text: 'Email changed. Use it next time you sign in.' }); }
    else setEmailStatus({ type: 'error', text: res.message });
  };

  /* Password */
  const score = passwordScore(passwordForm.newPassword);
  const mismatch = Boolean(passwordForm.confirmPassword) && passwordForm.confirmPassword !== passwordForm.newPassword;
  const passwordReady = passwordForm.currentPassword && passwordForm.newPassword.length >= 6 && passwordForm.newPassword === passwordForm.confirmPassword;
  const closePassword = () => { setPasswordOpen(false); setPasswordForm({ currentPassword: '', newPassword: '', confirmPassword: '' }); };
  const savePassword = async (e) => {
    e?.preventDefault();
    if (!passwordReady) return;
    setPasswordSaving(true);
    setPasswordStatus(null);
    const res = await updatePassword({ currentPassword: passwordForm.currentPassword, newPassword: passwordForm.newPassword });
    setPasswordSaving(false);
    if (res.success) { closePassword(); setPasswordStatus({ type: 'success', text: 'Password changed. Other devices were signed out.' }); }
    else setPasswordStatus({ type: 'error', text: res.message });
  };

  /* Delete */
  const closeDelete = () => { if (!deleteBusy) { setDeleteOpen(false); setDeleteWord(''); setDeleteError(null); } };
  const handleDelete = async () => {
    setDeleteBusy(true);
    setDeleteError(null);
    const res = await deleteAccount();
    setDeleteBusy(false);
    if (!res.success) setDeleteError(res.message || 'Could not delete the account. Please try again.');
  };

  /* Profile strength */
  const strength = [
    { key: 'photo', label: 'Profile photo', done: Boolean(user?.hasAvatar) },
    { key: 'handle', label: 'Handle', done: Boolean(user?.handle) },
    { key: 'bio', label: 'Short bio', done: Boolean(user?.bio?.trim()) },
    { key: 'location', label: 'Location', done: Boolean(user?.location?.trim()) },
    { key: 'links', label: 'A social link', done: SOCIALS.some(({ key }) => user?.socialLinks?.[key]) },
  ];
  const goStep = (item) => {
    if (item.key === 'photo') { if (item.done) goTo('pf-top'); else pickAvatar(); return; }
    const target = { handle: 'pf-handle', bio: 'pf-bio', location: 'pf-location', links: 'pf-social-first' }[item.key];
    goTo(target);
  };

  const flag = personal.location ? getFlagFromLocation(personal.location) : null;

  return (
    <div className="profile pf w-full min-h-full relative">
      <input type="file" ref={fileInputRef} className="hidden" accept="image/*" onChange={handleAvatarSelect}/>
      {cropImageSrc && <ImageCropperModal imageSrc={cropImageSrc} onCropComplete={handleCropComplete} onCancel={() => setCropImageSrc(null)}/>}

      <PageHeading title="Profile" icon={UserIcon}/>
      <p className="ui-lead">Your FileFlow identity. Name, bio and links are public; your email and password stay private.</p>

      <motion.div className="pf-content" variants={containerVariants} initial="hidden" animate="visible">
        <motion.div variants={itemVariants} id="pf-top" className="pf-card pf-card--hero">
          <Hero user={user} avatarBusy={avatarBusy} onPickAvatar={pickAvatar} onRemoveAvatar={() => setRemoveAvatarOpen(true)} strength={strength} onGo={goStep} goTo={goTo}/>
          <div className="pf-hero__status"><StatusNote status={avatarStatus}/></div>
        </motion.div>

        <div className="pf-row pf-row--details">
          {/* Public details */}
          <motion.section variants={itemVariants} id="personal" className="ui-panel pf-card" aria-labelledby="pf-personal-title">
            <CardHead icon={PenLine} tone="violet" title={<span id="pf-personal-title">Public details</span>} text="Shown on your public profile and in the community."/>
            <div className="pf-fields pf-fields--three">
              <div className="pf-field">
                <label className="ui-label" htmlFor="pf-name">Display name</label>
                <input id="pf-name" className={`ui-input pf-input${nameInvalid ? ' is-invalid' : ''}`} value={personal.name} autoComplete="name"
                  onChange={(e) => setPersonal((p) => ({ ...p, name: e.target.value }))} aria-invalid={nameInvalid || undefined}/>
                {nameInvalid && <span className="pf-hint is-error">Your name can't be empty.</span>}
              </div>
              <div className="pf-field">
                <label className="ui-label" htmlFor="pf-handle">Handle</label>
                <div className="pf-affix">
                  <AtSign size={15} className="pf-affix__lead" aria-hidden="true"/>
                  <input id="pf-handle" className={`ui-input pf-input pf-input--lead pf-input--mono${handleInvalid ? ' is-invalid' : ''}`} value={personal.handle} placeholder="your_name"
                    onChange={(e) => setPersonal((p) => ({ ...p, handle: cleanHandle(e.target.value) }))} spellCheck={false} aria-describedby="pf-handle-hint" aria-invalid={handleInvalid || undefined}/>
                </div>
                <span id="pf-handle-hint" className={`pf-hint${handleInvalid ? ' is-error' : ''}`}>
                  {handleInvalid ? '3 to 20 letters, numbers or _' : user?.role === 'admin' ? 'Letters, numbers and _' : 'Letters, numbers and _ · changeable once a week'}
                </span>
              </div>
              <div className="pf-field">
                <label className="ui-label" htmlFor="pf-location">Location</label>
                <div className="pf-affix">
                  {flag ? <span className="pf-affix__lead pf-affix__flag" aria-hidden="true">{flag}</span> : <MapPin size={15} className="pf-affix__lead" aria-hidden="true"/>}
                  <input id="pf-location" className="ui-input pf-input pf-input--lead" value={personal.location} placeholder="City, country" autoComplete="address-level2"
                    onChange={(e) => setPersonal((p) => ({ ...p, location: e.target.value }))}/>
                </div>
              </div>
              <div className="pf-field pf-field--wide">
                <div className="pf-field__top">
                  <label className="ui-label" htmlFor="pf-bio">Bio</label>
                  <span className={`pf-count${personal.bio.length > BIO_MAX - 20 ? ' is-near' : ''}`}>{personal.bio.length} / {BIO_MAX}</span>
                </div>
                <textarea id="pf-bio" className="ui-input pf-input pf-textarea" value={personal.bio} maxLength={Math.max(BIO_MAX, savedPersonal.bio.length)} rows={3}
                  placeholder="What you do, what you're working on, what you like…" onChange={(e) => setPersonal((p) => ({ ...p, bio: e.target.value }))}/>
              </div>
            </div>
            <StatusNote status={personalStatus}/>
            <SaveBar dirty={personalDirty} saving={personalSaving} canSave={!nameInvalid && !handleInvalid}
              onSave={savePersonal} onDiscard={() => { setPersonal(savedPersonal); setPersonalStatus(null); }}/>
          </motion.section>

          {/* Social links */}
          <motion.section variants={itemVariants} id="social" className="ui-panel pf-card" aria-labelledby="pf-social-title">
            <CardHead icon={Link2} tone="pink" title={<span id="pf-social-title">Social links</span>} text="Paste a profile link. Empty boxes stay hidden on your profile."/>
            <div className="pf-fields pf-fields--links">
              {SOCIALS.map(({ key, label, icon: Icon, hint }, index) => {
                const value = social[key];
                return <div key={key} className={`pf-link pf-brand--${key}${value ? ' is-filled' : ''}`}>
                  <label className="pf-link__brand" htmlFor={index === 0 ? 'pf-social-first' : `pf-social-${key}`} title={label}>
                    <Icon className="pf-link__icon" aria-hidden="true"/><span className="sr-only">{label}</span>
                  </label>
                  <input id={index === 0 ? 'pf-social-first' : `pf-social-${key}`} className="pf-link__input" value={value} placeholder={hint} spellCheck={false}
                    onChange={(e) => setSocial((s) => ({ ...s, [key]: e.target.value }))} aria-label={`${label} link`}/>
                  {value.trim() && <a className="pf-link__open" href={linkHref(value.trim())} target="_blank" rel="noreferrer" aria-label={`Open ${label} link`} title="Open link"><ExternalLink size={14}/></a>}
                </div>;
              })}
            </div>
            <StatusNote status={socialStatus}/>
            <SaveBar dirty={socialDirty} saving={socialSaving} onSave={saveSocial} onDiscard={() => { setSocial(savedSocial); setSocialStatus(null); }}/>
          </motion.section>
        </div>

        <div className="pf-row pf-row--account">
          {/* Email */}
          <motion.section variants={itemVariants} id="email" className="ui-panel pf-card" aria-labelledby="pf-email-title">
            <CardHead icon={Mail} tone="blue" title={<span id="pf-email-title">Email address</span>} text="Used to sign in. Never shown on your profile."/>
            <div className="pf-current">
              <span className="pf-current__value" title={user?.email}>{user?.email}</span>
              <span className="pf-private"><Lock size={12} aria-hidden="true"/>Private</span>
              {!emailOpen && <button type="button" className="ui-button ui-button--sm pf-current__btn" onClick={() => { setEmailOpen(true); setEmailStatus(null); }}>Change</button>}
            </div>
            <AnimatePresence initial={false}>
              {emailOpen && <motion.form className="pf-expand" onSubmit={saveEmail} {...reveal}>
                <div className="pf-expand__inner">
                  <div className="pf-field">
                    <label className="ui-label" htmlFor="pf-new-email">New email</label>
                    <input id="pf-new-email" type="email" className={`ui-input pf-input${emailForm.newEmail && !emailValid ? ' is-invalid' : ''}`} value={emailForm.newEmail} autoComplete="email"
                      placeholder="name@example.com" autoFocus onChange={(e) => setEmailForm((f) => ({ ...f, newEmail: e.target.value }))}/>
                    {emailForm.newEmail && !emailValid && <span className="pf-hint is-error">That doesn't look like an email address.</span>}
                    {emailValid && emailSame && <span className="pf-hint">That's already your email.</span>}
                  </div>
                  <div className="pf-field">
                    <label className="ui-label" htmlFor="pf-email-password">Current password</label>
                    <PasswordInput id="pf-email-password" value={emailForm.currentPassword} autoComplete="current-password" placeholder="To confirm it's you"
                      onChange={(v) => setEmailForm((f) => ({ ...f, currentPassword: v }))}/>
                  </div>
                  <div className="pf-expand__actions">
                    <button type="button" className="ui-button ui-button--ghost ui-button--sm" onClick={closeEmail} disabled={emailSaving}>Cancel</button>
                    <button type="submit" className="ui-button ui-button--gold ui-button--sm" disabled={emailSaving || !emailValid || emailSame || !emailForm.currentPassword}>
                      {emailSaving ? <Loader2 size={14} className="animate-spin" aria-hidden="true"/> : <Check size={14} aria-hidden="true"/>}Save email
                    </button>
                  </div>
                </div>
              </motion.form>}
            </AnimatePresence>
            <StatusNote status={emailStatus}/>
          </motion.section>

          {/* Password */}
          <motion.section variants={itemVariants} id="password" className="ui-panel pf-card" aria-labelledby="pf-password-title">
            <CardHead icon={KeyRound} tone="gold" title={<span id="pf-password-title">Password</span>} text="Changing it signs you out on every other device."/>
            <div className="pf-current">
              <span className="pf-current__value pf-current__dots" aria-label="Password hidden">••••••••••</span>
              <span className="pf-private"><ShieldCheck size={12} aria-hidden="true"/>Encrypted</span>
              {!passwordOpen && <button type="button" className="ui-button ui-button--sm pf-current__btn" onClick={() => { setPasswordOpen(true); setPasswordStatus(null); }}>Change</button>}
            </div>
            <AnimatePresence initial={false}>
              {passwordOpen && <motion.form className="pf-expand" onSubmit={savePassword} {...reveal}>
                <div className="pf-expand__inner">
                  <div className="pf-field">
                    <label className="ui-label" htmlFor="pf-pw-current">Current password</label>
                    <PasswordInput id="pf-pw-current" value={passwordForm.currentPassword} autoComplete="current-password"
                      onChange={(v) => setPasswordForm((f) => ({ ...f, currentPassword: v }))}/>
                  </div>
                  <div className="pf-field">
                    <label className="ui-label" htmlFor="pf-pw-new">New password</label>
                    <PasswordInput id="pf-pw-new" value={passwordForm.newPassword} autoComplete="new-password" placeholder="At least 6 characters"
                      onChange={(v) => setPasswordForm((f) => ({ ...f, newPassword: v }))}/>
                    {passwordForm.newPassword && <div className={`pf-meter pf-meter--${score}`} aria-live="polite">
                      <span className="pf-meter__bars" aria-hidden="true"><i/><i/><i/><i/></span>
                      <span className="pf-meter__label">{SCORE_LABEL[score]}</span>
                    </div>}
                  </div>
                  <div className="pf-field">
                    <label className="ui-label" htmlFor="pf-pw-confirm">Repeat new password</label>
                    <PasswordInput id="pf-pw-confirm" value={passwordForm.confirmPassword} autoComplete="new-password" invalid={mismatch}
                      onChange={(v) => setPasswordForm((f) => ({ ...f, confirmPassword: v }))}/>
                    {mismatch && <span className="pf-hint is-error">The two passwords don't match yet.</span>}
                    {!mismatch && passwordForm.confirmPassword && passwordForm.confirmPassword === passwordForm.newPassword && <span className="pf-hint is-ok"><Check size={13} aria-hidden="true"/>Passwords match</span>}
                  </div>
                  <div className="pf-expand__actions">
                    <button type="button" className="ui-button ui-button--ghost ui-button--sm" onClick={closePassword} disabled={passwordSaving}>Cancel</button>
                    <button type="submit" className="ui-button ui-button--gold ui-button--sm" disabled={passwordSaving || !passwordReady}>
                      {passwordSaving ? <Loader2 size={14} className="animate-spin" aria-hidden="true"/> : <Check size={14} aria-hidden="true"/>}Save password
                    </button>
                  </div>
                </div>
              </motion.form>}
            </AnimatePresence>
            <StatusNote status={passwordStatus}/>
          </motion.section>

          {/* Delete account */}
          <motion.section variants={itemVariants} id="delete" className="pf-card pf-danger" aria-labelledby="pf-delete-title">
            <CardHead icon={Trash2} tone="red" title={<span id="pf-delete-title">Delete account</span>} text="Closes your FileFlow account for good."/>
            <div className="pf-danger__body">
            <ul className="pf-danger__list">
              <li><X size={13} aria-hidden="true"/>You are signed out everywhere</li>
              <li><X size={13} aria-hidden="true"/>Your public profile disappears</li>
              <li><Check size={13} aria-hidden="true"/>Your files stay exactly where they are</li>
            </ul>
            <button type="button" className="ui-button ui-button--danger ui-button--sm pf-danger__btn" onClick={() => setDeleteOpen(true)}><Trash2 size={14} aria-hidden="true"/>Delete my account</button>
            </div>
          </motion.section>
        </div>
      </motion.div>

      <Modal isOpen={removeAvatarOpen} onClose={() => setRemoveAvatarOpen(false)} title="Remove your photo?" className="pf-modal">
        <p>Your profile will show the first letter of your name instead. You can add a new photo any time.</p>
        <div className="ui-modal__actions">
          <button type="button" className="ui-button ui-button--ghost" onClick={() => setRemoveAvatarOpen(false)}>Keep it</button>
          <button type="button" className="ui-button ui-button--danger" onClick={handleRemoveAvatar}><Trash2 size={15} aria-hidden="true"/>Remove photo</button>
        </div>
      </Modal>

      <Modal isOpen={deleteOpen} onClose={closeDelete} title="Delete your FileFlow account?" className="pf-modal pf-modal--danger">
        <p>Your account will be closed and your public profile and posts hidden. Files on this PC are not deleted.</p>
        <label className="ui-label pf-modal__label" htmlFor="pf-delete-word">Type <b>DELETE</b> to confirm</label>
        <input id="pf-delete-word" className="ui-input pf-input" value={deleteWord} onChange={(e) => setDeleteWord(e.target.value)} autoComplete="off" spellCheck={false} placeholder="DELETE"/>
        {deleteError && <p role="alert" className="pf-status pf-status--error"><TriangleAlert size={15} aria-hidden="true"/>{deleteError}</p>}
        <div className="ui-modal__actions">
          <button type="button" className="ui-button ui-button--ghost" onClick={closeDelete} disabled={deleteBusy}>Cancel</button>
          <button type="button" className="ui-button pf-btn-destroy" onClick={handleDelete} disabled={deleteBusy || deleteWord.trim().toUpperCase() !== 'DELETE'}>
            {deleteBusy ? <Loader2 size={15} className="animate-spin" aria-hidden="true"/> : <Trash2 size={15} aria-hidden="true"/>}Delete account
          </button>
        </div>
      </Modal>
    </div>
  );
}
