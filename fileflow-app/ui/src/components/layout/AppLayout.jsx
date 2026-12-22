import ContentTransition from '../common/ContentTransition';
import ErrorBoundary from '../common/ErrorBoundary';
import CustomSelect from '../common/Select';
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { applyAccent } from '../../store/accentTheme';
import { useLocation, useOutlet } from 'react-router-dom';
import { MonitorUp, MousePointerSquareDashed } from 'lucide-react';
import { useSettingsStore } from '../../store/useSettingsStore';
import { useAuthStore } from '../../store/useAuthStore';
import { markTiming } from '../../utils/frameTiming';
import TopRibbon from './TopRibbon';
import { SearchEngineProvider } from '../../context/SearchEngineContext';
import FloatingDock from './FloatingDock';
import MatrixBackground from '../MatrixBackground';

export default function AppLayout() {
  const location = useLocation();
  const currentOutlet = useOutlet();
  const scrollContainerRef = useRef(null);

  // Top ribbon or floating dock; retired sidebar preferences migrate to ribbon.
  const { animatedBackground, backgroundStyle, setBackgroundStyle, accentTheme } = useSettingsStore();
  // While Home's welcome greeting plays, the navigation waits off-stage and then fades in
  // as the greeting docks, so the greeting gets the screen to itself.
  const hasSeenIntro = useAuthStore((state) => state.hasSeenIntro);
  const introRunning = !hasSeenIntro && location.pathname === '/';

  // The chosen accent applies inside the signed-in app; the login screen keeps its own colours.
  useLayoutEffect(() => {
    applyAccent(accentTheme);
    return () => applyAccent('purple');
  }, [accentTheme]);
  const [navLayout, setNavLayout] = useState(() => {
    return localStorage.getItem('fileflow_nav_layout_v2') === 'dock' ? 'dock' : 'ribbon';
  });

  useEffect(() => {
    localStorage.setItem('fileflow_nav_layout_v2', navLayout);
  }, [navLayout]);

  useEffect(() => { markTiming(`page:${location.pathname}`); }, [location.pathname]);

  useEffect(() => {
    if (scrollContainerRef.current) {
      scrollContainerRef.current.scrollTo({ top: 0, left: 0, behavior: 'instant' });
    }
  }, [location.pathname]);

  return (
    <SearchEngineProvider>
    <div className={`app-layout app-layout--redesigned${backgroundStyle === 'matrix' ? '' : ' app-layout--shared-bg'} flex h-screen w-full overflow-hidden relative z-10${introRunning ? ' app-layout--intro' : ''}`}>
      
      
      <div className="flex-1 flex flex-col h-full relative w-full">
        
        {navLayout === 'ribbon' && <TopRibbon />}
        {navLayout === 'dock' && <FloatingDock />}

        {/* The grid-and-glow background is the shared one from App.jsx (also behind the login
            screen); only the Matrix style is drawn here, on top of it. */}
        {backgroundStyle === 'matrix' && <MatrixBackground animated={animatedBackground} />}

        <div ref={scrollContainerRef} className={`workspace-scroll flex-1 overflow-y-auto w-full relative z-10 ${navLayout === 'dock' ? 'pb-24' : ''}`}>
          <main className="workspace-page min-h-full flex flex-col w-full relative">
            <ContentTransition viewKey={location.pathname.startsWith('/functions') ? '/functions' : location.pathname} className="content-transition--page"><ErrorBoundary resetKey={location.pathname}>{currentOutlet}</ErrorBoundary></ContentTransition>
          </main>
        </div>
      </div>

      {/* Dev Navigation Switcher */}
      <div className="nav-switcher fixed bottom-6 right-6 z-50 flex items-center">
        <label className="background-picker">
          <span className="sr-only">Background style</span>
          <CustomSelect aria-label="Background style" value={backgroundStyle} onChange={event => setBackgroundStyle(event.target.value)}>
            <option value="matrix">Matrix</option>
            <option value="orbs">Orbs &amp; grid</option>
          </CustomSelect>
        </label>
<button 
          onClick={() => setNavLayout('ribbon')}
          className={`nav-switcher__btn flex items-center justify-center ${navLayout === 'ribbon' ? 'nav-switcher__btn--active' : ''}`}
          title="Top Ribbon Navigation"
        >
          <MonitorUp size={16} />
        </button>
        <button 
          onClick={() => setNavLayout('dock')}
          className={`nav-switcher__btn flex items-center justify-center ${navLayout === 'dock' ? 'nav-switcher__btn--active' : ''}`}
          title="Floating Dock Navigation"
        >
          <MousePointerSquareDashed size={16} />
        </button>
      </div>
    </div>
    </SearchEngineProvider>
  );
}
