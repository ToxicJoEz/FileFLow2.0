import SemanticCacheSettings from '../components/SemanticCacheSettings';
import TextIndexSettings from '../components/TextIndexSettings';
import SemanticPerformanceSettings from '../components/SemanticPerformanceSettings';
import { Settings as SettingsIcon } from 'lucide-react';
import PageHeading from '../components/PageHeading';
import React, { useState, useRef, useEffect } from 'react';
import PillTabs from '../components/common/PillTabs';
import { motion } from 'framer-motion';
import { Folder, RefreshCw, Trash2, Sparkles, Key, Cloud, LogOut, Laptop, Loader2, HardDrive, Plus } from 'lucide-react';
import { useAuthStore } from '../store/useAuthStore';
import { useSettingsStore } from '../store/useSettingsStore';
import { ACCENT_THEMES } from '../store/accentTheme';
import DiagnosticsDelivery from '../components/DiagnosticsDelivery';

// ── Animation Variants ──────────────────────────────────────────────────────

const containerVariants = {
  hidden: { opacity: 0 },
  visible: {
    opacity: 1,
    transition: {
      staggerChildren: 0.08,
      delayChildren: 0.1,
    }
  },
  exit: {
    opacity: 0,
    transition: { duration: 0.1 }
  }
};

const itemVariants = {
  hidden: { opacity: 0, y: 16, scale: 0.98 },
  visible: { 
    opacity: 1, 
    y: 0, 
    scale: 1,
    transition: { 
      duration: 0.18, 
      ease: [0.16, 1, 0.3, 1] 
    } 
  },
  exit: {
    opacity: 0,
    transition: { duration: 0.1 }
  }
};

const tabs = [
  { key: 'general', label: 'General', icon: Laptop },
  { key: 'vaults', label: 'Folders', icon: Folder },
  { key: 'hotkeys', label: 'Shortcuts', icon: Key },
  { key: 'search', label: 'Search', icon: Sparkles },
  { key: 'storage', label: 'Storage & privacy', icon: HardDrive },
  { key: 'account', label: 'Account', icon: Cloud },
];

const initialDirectories = [
  {
    id: 1,
    path: 'C:\\Users\\User\\Documents',
    info: '2,410 files indexed · Synced 4m ago',
    tag: 'Active',
    tagClass: 'settings__vault-tag--active',
  },
  {
    id: 2,
    path: 'C:\\Users\\User\\Developer\\Projects',
    info: '12,180 files indexed · Synced 12m ago',
    tag: 'Deep Watch',
    tagClass: 'settings__vault-tag--deep',
  },
  {
    id: 3,
    path: 'C:\\Users\\User\\Downloads',
    info: '3,750 files indexed · Continuous I/O daemon',
    tag: 'Realtime',
    tagClass: 'settings__vault-tag--realtime',
  },
];


export default function Settings() {
  const user = useAuthStore((state) => state.user);
  const logoutUser = useAuthStore((state) => state.logoutUser);
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  const handleLogout = async () => {
    setIsLoggingOut(true);
    await logoutUser();
  };

  const [activeTab, setActiveTab] = useState('general');
  const [directories, setDirectories] = useState(initialDirectories);

  // Settings State
  const [launchAtStartup, setLaunchAtStartup] = useState(true);
  const [minimizeToTray, setMinimizeToTray] = useState(true);
  const [notifyOnSync, setNotifyOnSync] = useState(false);
  const accentTheme = useSettingsStore((state) => state.accentTheme);
  const setAccentTheme = useSettingsStore((state) => state.setAccentTheme);

  const [watchRealtime, setWatchRealtime] = useState(true);
  const excludeNodeModules = useSettingsStore((state) => state.skipJunkFolders);
  const setExcludeNodeModules = useSettingsStore((state) => state.setSkipJunkFolders);
  const [quickLookPreview, setQuickLookPreview] = useState(true);
  const [sensitivity, setSensitivity] = useState('balanced');

  // Section Refs for Scrolling
  const sectionRefs = {
    general: useRef(null),
    vaults: useRef(null),
    hotkeys: useRef(null),
    search: useRef(null),
    storage: useRef(null),
    account: useRef(null),
  };
  const scrolling = useRef(0);

  // Highlight the section being read while the page scrolls.
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return undefined;
    const observer = new IntersectionObserver(entries => {
      if (Date.now() < scrolling.current) return;
      const visible = entries.filter(entry => entry.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (visible) setActiveTab(visible.target.dataset.section);
    }, {rootMargin: '-20% 0px -65% 0px'});
    Object.values(sectionRefs).forEach(ref => ref.current && observer.observe(ref.current));
    return () => observer.disconnect();
  }, []);

  const scrollToSection = (id) => {
    setActiveTab(id);
    scrolling.current = Date.now() + 700;
    const target = sectionRefs[id]?.current;
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  const removeDirectory = (id) => {
    setDirectories((prev) => prev.filter((d) => d.id !== id));
  };

  return (
    <div className="w-full min-h-full flex flex-col relative settings">
      {/* Top Settings Header */}
      <PageHeading title="Settings" icon={SettingsIcon} />

      <p className="settings__lead">Choose how FileFlow starts, searches and stores data on this computer.</p>
      <nav className="settings__tabs" aria-label="Settings sections">
        <PillTabs id="settings" vertical items={tabs.map(tab => tab.key === 'vaults' ? {...tab, badge: directories.length} : tab)} value={activeTab} onChange={scrollToSection} label="Settings sections"/>
      </nav>

      {/* Settings Cards Container (Graceful Staggered Entrance) */}
      <motion.div 
        variants={containerVariants}
        initial="hidden"
        animate="visible"
        className="relative z-10 settings__content"
      >
        {/* ── Section 1: General ─────────────────────────────────── */}
        <motion.section 
          ref={sectionRefs.general}
          data-section="general"
          variants={itemVariants}
          className="overflow-hidden settings__card"
        >
          <div className="flex items-center justify-between settings__card-header">
            <div>
              <h2 className="flex items-center settings__card-title">
                <Laptop size={16} className="settings__card-icon" />
                General
              </h2>
            </div>
          </div>

          <div className="settings__card-body">
            {/* Launch on Startup */}
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">Launch FileFlow at Windows startup</div>
              </div>
              <button
                role="switch" aria-checked={launchAtStartup} aria-label="Launch FileFlow at Windows startup"
                onClick={() => setLaunchAtStartup(!launchAtStartup)}
                className={`flex items-center settings__toggle ${launchAtStartup ? 'settings__toggle--active' : ''}`}
                type="button"
              >
                <div className="settings__toggle-knob" />
              </button>
            </div>

            {/* Minimize to Tray */}
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">Minimize to System Tray on close</div>
              </div>
              <button
                role="switch" aria-checked={minimizeToTray} aria-label="Minimize to system tray on close"
                onClick={() => setMinimizeToTray(!minimizeToTray)}
                className={`flex items-center settings__toggle ${minimizeToTray ? 'settings__toggle--active' : ''}`}
                type="button"
              >
                <div className="settings__toggle-knob" />
              </button>
            </div>

            {/* Accent Theme */}
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">Accent color</div>
                <div className="settings__row-desc">Recolors the whole app. FileFlow remembers your choice.</div>
              </div>
              <PillTabs id="accent" choice label="Accent color" items={ACCENT_THEMES.map(th => ({key: th.id, label: th.label, swatch: th.color}))} value={accentTheme} onChange={setAccentTheme}/>
            </div>

            {/* Notifications */}
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">System index notifications</div>
              </div>
              <button
                role="switch" aria-checked={notifyOnSync} aria-label="System index notifications"
                onClick={() => setNotifyOnSync(!notifyOnSync)}
                className={`flex items-center settings__toggle ${notifyOnSync ? 'settings__toggle--active' : ''}`}
                type="button"
              >
                <div className="settings__toggle-knob" />
              </button>
            </div>
          </div>
        </motion.section>

        {/* ── Section 2: Folders ──────────────────────── */}
        <motion.section 
          ref={sectionRefs.vaults}
          data-section="vaults"
          variants={itemVariants}
          className="overflow-hidden settings__card"
        >
          <div className="flex items-center justify-between settings__card-header">
            <div>
              <h2 className="flex items-center settings__card-title">
                <Folder size={16} className="settings__card-icon" />
                Folders
              </h2>
            </div>
            <button 
              className="ui-button"
              type="button"
            >
              <Plus size={15} aria-hidden="true"/>Add folder
            </button>
          </div>

          {/* Vault items list */}
          <div className="settings__card-body">
            {directories.map((dir) => (
              <div key={dir.id} className="flex items-center justify-between settings__vault-item">
                <div className="flex items-center settings__vault-info">
                  <div className="flex items-center justify-center shrink-0 settings__vault-icon">
                    <Folder size={16} />
                  </div>
                  <div className="settings__vault-text">
                    <div className="settings__vault-path">
                      {dir.path}
                    </div>
                    <div className="settings__vault-meta">
                      {dir.info}
                    </div>
                  </div>
                </div>

                <div className="flex items-center shrink-0 settings__vault-actions">
                  <span className={`settings__vault-tag ${dir.tagClass}`}>
                    {dir.tag}
                  </span>
                  <button 
                    title="Sync directory" aria-label={`Sync ${dir.path}`}
                    className="ui-icon-button" 
                    type="button"
                  >
                    <RefreshCw size={15} />
                  </button>
                  <button 
                    onClick={() => removeDirectory(dir.id)}
                    title="Remove directory" aria-label={`Remove ${dir.path}`}
                    className="ui-icon-button ui-icon-button--danger" 
                    type="button"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </div>
            ))}
          </div>

          {/* Toggles inside Directory Card */}
          <div className="settings__card-footer-options">
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">
                  Watch filesystem changes in real-time
                </div>
              </div>
              <button
                role="switch" aria-checked={watchRealtime} aria-label="Watch filesystem changes in real time"
                onClick={() => setWatchRealtime(!watchRealtime)}
                className={`flex items-center settings__toggle ${watchRealtime ? 'settings__toggle--active' : ''}`}
                type="button"
              >
                <div className="settings__toggle-knob" />
              </button>
            </div>

            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">
                  Skip junk folders
                </div>
                <div className="settings__row-desc">
                  Search leaves out hidden and tooling folders such as .git, node_modules, __pycache__ and the Recycle Bin, plus Office lock files (~$). A folder you pick yourself is always searched.
                </div>
              </div>
              <button
                role="switch" aria-checked={excludeNodeModules} aria-label="Skip junk folders"
                onClick={() => setExcludeNodeModules(!excludeNodeModules)}
                className={`flex items-center settings__toggle ${excludeNodeModules ? 'settings__toggle--active' : ''}`}
                type="button"
              >
                <div className="settings__toggle-knob" />
              </button>
            </div>
          </div>
        </motion.section>

        {/* ── Section 3: Shortcuts ────────────────────── */}
        <motion.section 
          ref={sectionRefs.hotkeys}
          data-section="hotkeys"
          variants={itemVariants}
          className="overflow-hidden settings__card"
        >
          <div className="settings__card-header">
            <h2 className="flex items-center settings__card-title">
              <Key size={16} className="settings__card-icon" />
              Keyboard shortcuts
            </h2>
          </div>

          <div className="settings__card-body">
            {/* Global Hotkey */}
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">Open search</div>
              </div>
              <button 
                className="ui-button ui-button--sm settings__hotkey"
                type="button"
              >
                <kbd className="settings__kbd">Alt + Space</kbd>
                <span className="settings__kbd-hint">(click to edit)</span>
              </button>
            </div>

            {/* Quick-Look Toggle */}
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">Preview with Space</div>
              </div>
              <button
                role="switch" aria-checked={quickLookPreview} aria-label="Preview with Space"
                onClick={() => setQuickLookPreview(!quickLookPreview)}
                className={`flex items-center settings__toggle ${quickLookPreview ? 'settings__toggle--active' : ''}`}
                type="button"
              >
                <div className="settings__toggle-knob" />
              </button>
            </div>

            {/* Quick Dismiss */}
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">Dismiss with Escape</div>
              </div>
              <span className="settings__kbd-static">
                Esc
              </span>
            </div>
          </div>
        </motion.section>

        {/* ── Section 4: Search ────────────────────────────── */}
        <motion.section 
          ref={sectionRefs.search}
          data-section="search"
          variants={itemVariants}
          className="overflow-hidden settings__card"
        >
          <div className="settings__card-header">
            <h2 className="flex items-center settings__card-title">
              <Sparkles size={16} className="settings__card-icon" />
              Search
            </h2>
          </div>

          <div className="settings__card-body">
            {/* Search Sensitivity */}
            <div className="flex items-center justify-between settings__row">
              <div>
                <div className="settings__row-title">Search Sensitivity</div>
              </div>
              <PillTabs id="sensitivity" choice label="Search sensitivity" items={[{key: 'precise', label: 'Precise'}, {key: 'balanced', label: 'Balanced'}, {key: 'deep', label: 'Broad'}]} value={sensitivity} onChange={setSensitivity}/>
            </div>

            <SemanticPerformanceSettings/>

          </div>
        </motion.section>

        {/* ── Section 5: Storage & privacy ─────────────────── */}
        <motion.section
          ref={sectionRefs.storage}
          data-section="storage"
          variants={itemVariants}
          className="overflow-hidden settings__card"
        >
          <div className="settings__card-header">
            <h2 className="flex items-center settings__card-title">
              <HardDrive size={16} className="settings__card-icon" />
              Storage &amp; privacy
            </h2>
          </div>
          <div className="settings__card-body">
            <TextIndexSettings/>
            <SemanticCacheSettings/>
            <div className="settings__row">
              <div className="settings__row-title">Technical diagnostics</div>
              <p className="settings__row-desc">Search outcomes, durations, file type counts and error codes are shared with FileFlow's administrators so problems can be fixed. Search words, file names, folders and document text are never included.</p>
              <DiagnosticsDelivery />
            </div>
          </div>
        </motion.section>

        {/* ── Section 6: Account ─────────────────────────── */}
        <motion.section 
          ref={sectionRefs.account}
          data-section="account"
          variants={itemVariants}
          className="overflow-hidden settings__card"
        >
          <div className="settings__card-header">
            <h2 className="flex items-center settings__card-title">
              <Cloud size={16} className="settings__card-icon" />
              Account
            </h2>
          </div>

          <div className="settings__card-body">
            {/* User Profile Overview */}
            <div className="flex items-center justify-between settings__profile-row">
              <div className="flex items-center settings__profile-info">
                <div className="relative overflow-hidden shrink-0 settings__avatar">
                  {user?.hasAvatar ? (
                    <img 
                      src={`${import.meta.env.PROD ? 'https://fileflow20-production.up.railway.app' : ''}/api/users/${user._id}/avatar?v=${user.avatarVersion || 0}`}
                      alt="Avatar" 
                      className="w-full h-full settings__avatar-img" 
                    />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center settings__avatar-fallback">
                      {user?.name ? user.name.charAt(0).toUpperCase() : 'U'}
                    </div>
                  )}
                </div>
                <div>
                  <div className="settings__profile-name">{user?.name || 'User'}</div>
                  <div className="settings__profile-email">{user?.email || 'user@fileflow.com'}</div>
                </div>
              </div>

              <button 
                onClick={handleLogout}
                disabled={isLoggingOut}
                className="ui-button ui-button--danger"
                type="button"
              >
                {isLoggingOut ? <Loader2 size={14} className="animate-spin" /> : <LogOut size={14} />}
                <span>{isLoggingOut ? 'Signing out…' : 'Sign out'}</span>
              </button>
            </div>


          </div>
        </motion.section>

      </motion.div>
    </div>
  );
}
