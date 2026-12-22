import React from 'react';
import { motion } from 'framer-motion';
import { useLocation, useNavigate } from 'react-router-dom';
import { Home, Search, Box, Settings, User, LayoutDashboard } from 'lucide-react';
import { useAuthStore } from '../../store/useAuthStore';
import { getAdminNavItems } from './adminNavigation';

export default function FloatingDock() {
  const navigate = useNavigate();
  const user = useAuthStore(state => state.user);
  const location = useLocation();

  const navItems = [
    { icon: Home, label: 'Home', path: '/' },
    { icon: LayoutDashboard, label: 'Dashboard', path: '/dashboard' },
    { icon: Box, label: 'Functions', path: '/functions' },
    { icon: Settings, label: 'Settings', path: '/settings' },
    ...getAdminNavItems(user),
    { icon: User, label: 'Profile', path: '/profile' },
  ];

  return (
    <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 floating-dock">
      <nav className="flex items-center gap-2 floating-dock__nav" aria-label="Main">
        {navItems.map((item) => {
          const isActive = location.pathname === item.path || (item.path !== '/' && location.pathname.startsWith(item.path));
          const Icon = item.icon;
          
          return (
            <button
              key={item.path}
              type="button"
              onClick={() => navigate(item.path)}
              aria-current={isActive ? 'page' : undefined}
              className={`relative flex flex-col items-center justify-center w-16 h-14 floating-dock__btn ${
                isActive ? 'floating-dock__btn--active' : ''
              }`}
            >
              {isActive && (
                <motion.div 
                  layoutId="dock-indicator"
                  className="absolute inset-0 floating-dock__indicator"
                  transition={{ type: "spring", bounce: 0.2, duration: 0.6 }}
                />
              )}
              
              <Icon size={20} className={`relative z-10 mb-1 floating-dock__icon ${isActive ? 'floating-dock__icon--active' : ''}`} />
              <span className="relative z-10 floating-dock__label">{item.label}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
