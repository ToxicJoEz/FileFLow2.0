import React from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { useLocation, useNavigate } from 'react-router-dom';
import { Home, Box, Settings, LogOut, Loader2, Sparkles, LayoutDashboard } from 'lucide-react';
import { useSettingsStore } from '../../store/useSettingsStore';
import { useAuthStore } from '../../store/useAuthStore';
import { getAdminNavItems } from './adminNavigation';

export default function TopRibbon() {
  const navigate = useNavigate();
  const { animatedBackground, toggleAnimatedBackground } = useSettingsStore();
  const location = useLocation();
  const user = useAuthStore((state) => state.user);
  const logoutUser = useAuthStore((state) => state.logoutUser);
  const [isLoggingOut, setIsLoggingOut] = React.useState(false);
  const reduced = useReducedMotion();

  const handleLogout = async () => {
    setIsLoggingOut(true);
    await logoutUser();
  };

  const navItems = [
    { icon: Home, label: 'Home', path: '/' },
    { icon: LayoutDashboard, label: 'Dashboard', path: '/dashboard' },
    { icon: Box, label: 'Functions', path: '/functions' },
    { icon: Settings, label: 'Settings', path: '/settings' },
    ...getAdminNavItems(user),
  ];

  return (
    <div className="top-ribbon w-full shrink-0 relative z-50">
      
      {/* Brand & Main Nav */}
      <div className="top-ribbon__workspace">
        <button className="top-ribbon__identity" onClick={() => navigate('/')} aria-label="FileFlow home">
          <span className="top-ribbon__symbol" aria-hidden="true"><i /><i /><i /></span>
          <span className="top-ribbon__brand">FileFlow<span className="top-ribbon__brand-dot">.</span></span>
        </button>

        <nav className="top-ribbon__navigation" aria-label="Main navigation">
          {navItems.map((item) => {
            const isActive = location.pathname === item.path || (item.path !== '/' && location.pathname.startsWith(item.path));
            const Icon = item.icon;
            
            return (
              <button
                key={item.path}
                aria-current={isActive ? 'page' : undefined}
                onClick={() => navigate(item.path)}
                className={`top-ribbon__nav-btn relative flex items-center gap-2 ${
                  isActive ? 'top-ribbon__nav-btn--active' : 'top-ribbon__nav-btn--inactive'
                }`}
              >
                {isActive && <motion.span layoutId="ribbon-pill" className="top-ribbon__pill" transition={reduced ? {duration: 0} : {type: 'spring', stiffness: 420, damping: 36}}/>}
                <Icon size={16} className="relative" />
                <span className="relative">{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Right side: Profile & Logout */}
      <div className="top-ribbon__utilities">
        <button 
          onClick={toggleAnimatedBackground}
          aria-pressed={animatedBackground}
          aria-label="Animated background"
          className={`top-ribbon__ambience w-8 h-8 flex items-center justify-center rounded-lg transition-colors ${animatedBackground ? 'text-[var(--ui-violet)] bg-[#8b5cf615]' : 'text-[var(--text-muted)] hover:bg-[#ffffff0a]'}`}
          title={animatedBackground ? "Disable Animated Background" : "Enable Animated Background"}
        >
          <Sparkles size={16} />
        </button>
        {/* Profile Card */}
        <button 
          onClick={() => navigate('/profile')}
          aria-label="Open your profile"
          className="top-ribbon__profile flex items-center gap-3"
        >
          <div className="top-ribbon__profile-avatar w-7 h-7 overflow-hidden">
            {user?.hasAvatar ? (
              <img src={`${import.meta.env.PROD ? 'https://fileflow20-production.up.railway.app' : ''}/api/users/${user._id}/avatar?v=${user.avatarVersion || 0}`} alt="Avatar" className="w-full h-full object-cover" />
            ) : (
              <div className="top-ribbon__profile-fallback w-full h-full flex items-center justify-center">
                {user?.name ? user.name.charAt(0) : 'U'}
              </div>
            )}
          </div>
          <div className="top-ribbon__profile-copy flex flex-col text-left">
            <span className="top-ribbon__profile-name">{user?.name || 'User'}</span>
            
          </div>
        </button>

        <button
          onClick={handleLogout}
          aria-label="Sign out"
          title="Sign out"
          disabled={isLoggingOut}
          className="top-ribbon__logout w-10 h-10 flex items-center justify-center"
        >
          {isLoggingOut ? <Loader2 size={16} className="animate-spin" /> : <LogOut size={16} />}
        </button>
      </div>
    </div>
  );
}
