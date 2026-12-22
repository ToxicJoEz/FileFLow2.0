import React from 'react';
import { useSettingsStore } from '../store/useSettingsStore';
import GridPulseBackground from './GridPulseBackground';

// The one dark background for the whole app: faint grid, softly pulsing outlined squares and
// slow purple glows. It is mounted once in App.jsx and stays put underneath the splash, the
// login screen and the signed-in app, so moving between them never restarts or swaps it.
// It carries the saved accent itself (data-accent on this element, see theme-accents.postcss.js),
// so its colour doesn't jump when the login screen hands over to the themed app.
export default function AppBackground() {
  const animated = useSettingsStore((state) => state.animatedBackground);
  const accent = useSettingsStore((state) => state.accentTheme);

  return (
    <div className="app-bg" aria-hidden="true" data-accent={accent === 'purple' ? undefined : accent}>
      <div className="app-bg__grid" />
      <GridPulseBackground animated={animated} />
      {animated ? (
        <div className="app-bg__glows">
          <div className="app-bg__glow app-bg__glow--1" />
          <div className="app-bg__glow app-bg__glow--2" />
          <div className="app-bg__glow app-bg__glow--3" />
        </div>
      ) : (
        <div className="app-bg__glow app-bg__glow--still" />
      )}
    </div>
  );
}
