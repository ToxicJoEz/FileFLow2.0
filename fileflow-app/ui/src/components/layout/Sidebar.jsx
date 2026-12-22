import React, { useState, useEffect } from 'react';
import { NavLink, useNavigate, useLocation } from 'react-router-dom';
import { motion, AnimatePresence, LayoutGroup } from 'framer-motion';
import { 
  Home, Search, Box, Settings, 
  ChevronLeft, ChevronRight, LogOut, Loader2, User,
  LayoutDashboard
} from 'lucide-react';
import { useAuthStore } from '../../store/useAuthStore';
import { getAdminNavItems } from './adminNavigation';

export default function Sidebar() {
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const user = useAuthStore((state) => state.user);
  const logoutUser = useAuthStore((state) => state.logoutUser);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    const saved = localStorage.getItem('fileflow_sidebar_collapsed');
    if (saved) setIsCollapsed(JSON.parse(saved));
  }, []);

  const toggle = () => {
    setIsCollapsed(!isCollapsed);
    localStorage.setItem('fileflow_sidebar_collapsed', JSON.stringify(!isCollapsed));
  };

  const handleLogout = async () => {
    setIsLoggingOut(true);
    await logoutUser();
  };

  const menuItems = [
    { icon: Home, label: 'Home', path: '/' },
    { icon: LayoutDashboard, label: 'Dashboard', path: '/dashboard' },
    { icon: Box, label: 'Functions', path: '/functions' },
    { icon: Settings, label: 'Settings', path: '/settings' },
    ...getAdminNavItems(user),
  ];

  return (
    <motion.aside
      initial={false}
      animate={{ width: isCollapsed ? 76 : 256 }}
      transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
      className="sidebar flex flex-col justify-between shrink-0 relative z-20"
    >
      {/* Top section: Brand & Navigation */}
      <div className="sidebar__top flex flex-col">
        {/* Brand & Collapse Chevron */}
        <div className={`sidebar__brand-container flex items-center ${isCollapsed ? 'justify-center' : 'sidebar__brand-container--expanded justify-between'}`}>
          <AnimatePresence initial={false}>
            {!isCollapsed && (
              <motion.div
                initial={{ opacity: 0, width: 0 }}
                animate={{ opacity: 1, width: 'auto' }}
                exit={{ opacity: 0, width: 0 }}
                transition={{ duration: 0.15 }}
                className="overflow-hidden whitespace-nowrap"
              >
                <span className="sidebar__brand-text flex items-center">
                  FileFlow<span className="sidebar__brand-dot">.</span>
                </span>
              </motion.div>
            )}
          </AnimatePresence>

          <button
            onClick={toggle}
            aria-label="Toggle sidebar"
            className="sidebar__toggle flex items-center justify-center shrink-0"
          >
            {isCollapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}
          </button>
        </div>

        {/* Navigation Items */}
        <LayoutGroup>
          <nav aria-label="Main Navigation" className="sidebar__nav flex flex-col relative">
            {menuItems.map((item) => {
              const isActive = location.pathname === item.path || (item.path !== '/' && location.pathname.startsWith(item.path));
              return (
              <button
                key={item.path}
                onClick={() => navigate(item.path)}
                className={`sidebar__link flex items-center relative w-full ${
                  isActive ? 'sidebar__link--active' : ''
                }`}
              >
                {/* Sliding Active Background */}
                {isActive && (
                  <motion.div
                    layoutId="activeTabBackground"
                    className="sidebar__link-bg absolute inset-0 z-0"
                    initial={false}
                    transition={{ type: "spring", stiffness: 500, damping: 35 }}
                  />
                )}
                
                {/* Link Content - FIXED 48px icon slot keeps icons always dead centered */}
                <div className="relative z-10 flex items-center w-full h-full">
                  <div className="sidebar__link-icon shrink-0 flex items-center justify-center">
                    <item.icon size={19} strokeWidth={isActive ? 2.2 : 1.8} />
                  </div>
                  <AnimatePresence initial={false}>
                    {!isCollapsed && (
                      <motion.div
                        initial={{ opacity: 0, width: 0 }}
                        animate={{ opacity: 1, width: 'auto' }}
                        exit={{ opacity: 0, width: 0 }}
                        transition={{ duration: 0.15 }}
                        className="sidebar__link-label-wrapper overflow-hidden whitespace-nowrap"
                      >
                        <span className="truncate block">{item.label}</span>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>
              </button>
            )})}
          </nav>
        </LayoutGroup>
      </div>

      {/* Bottom Sidebar Section: Log Out & User Profile */}
      <div className="sidebar__bottom mt-auto">
        {/* Log Out Button */}
        <button
          onClick={handleLogout}
          disabled={isLoggingOut}
          className={`sidebar__logout flex items-center w-full group ${isLoggingOut ? 'sidebar__logout--loading' : ''}`}
        >
          <div className="sidebar__logout-icon shrink-0 flex items-center justify-center">
            {isLoggingOut ? (
              <Loader2 size={18} className="animate-spin" />
            ) : (
              <LogOut size={18} className="sidebar__logout-svg" />
            )}
          </div>
          <AnimatePresence initial={false}>
            {!isCollapsed && (
              <motion.span
                initial={{ opacity: 0, width: 0 }}
                animate={{ opacity: 1, width: 'auto' }}
                exit={{ opacity: 0, width: 0 }}
                className="whitespace-nowrap overflow-hidden"
              >
                {isLoggingOut ? 'Logging out...' : 'Log out'}
              </motion.span>
            )}
          </AnimatePresence>
        </button>

        {/* Profile Card */}
        <div 
          onClick={() => navigate('/profile')}
          className={`sidebar__profile flex items-center ${isCollapsed ? 'justify-center' : 'sidebar__profile--expanded'}`}
        >
          {/* User Avatar */}
          <div className={`sidebar__avatar shrink-0 overflow-hidden relative ${isCollapsed ? 'mx-auto' : ''}`}>
            {user?.hasAvatar ? (
              <img 
                src={`${import.meta.env.PROD ? 'https://fileflow20-production.up.railway.app' : ''}/api/users/${user._id}/avatar?v=${user.avatarVersion || 0}`}
                alt="Avatar" 
                className="w-full h-full object-cover" 
              />
            ) : (
              <div className="sidebar__avatar-fallback w-full h-full flex items-center justify-center">
                {user?.name ? user.name.charAt(0).toUpperCase() : 'U'}
              </div>
            )}
          </div>

          {/* Name & Email */}
          <AnimatePresence initial={false}>
            {!isCollapsed && (
              <motion.div
                initial={{ opacity: 0, width: 0 }}
                animate={{ opacity: 1, width: 'auto' }}
                exit={{ opacity: 0, width: 0 }}
                transition={{ duration: 0.15 }}
                className="sidebar__profile-info flex flex-col min-w-0 overflow-hidden"
              >
                <span className="sidebar__profile-name truncate block">
                  {user?.name || 'User'}
                </span>
                <span className="sidebar__profile-email truncate block">
                  {user?.email || 'user@fileflow.com'}
                </span>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </motion.aside>
  );
}
