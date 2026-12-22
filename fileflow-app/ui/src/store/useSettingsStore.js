import { create } from 'zustand';
import { readAccent, saveAccent, switchAccent } from './accentTheme';

const getInitialAnimate = () => {
  const val = localStorage.getItem('fileflow_animated_bg');
  if (val === null) return true; // Default to true
  return val === 'true';
};

export const useSettingsStore = create((set) => ({
  backgroundStyle: localStorage.getItem('fileflow_background_style_v2') === 'matrix' ? 'matrix' : 'orbs',
  setBackgroundStyle: (style) => {
    if (!['orbs', 'matrix'].includes(style)) return;
    localStorage.setItem('fileflow_background_style_v2', style);
    set({ backgroundStyle: style });
  },
  // Search skips tooling and system folders (.git, node_modules, recycle bin...) unless turned off.
  skipJunkFolders: (() => { try { return localStorage.getItem('fileflow_skip_junk') !== 'false'; } catch { return true; } })(),
  setSkipJunkFolders: (value) => {
    try { localStorage.setItem('fileflow_skip_junk', String(Boolean(value))); } catch { /* storage unavailable */ }
    set({ skipJunkFolders: Boolean(value) });
  },
  // Accent theme, remembered between launches.
  accentTheme: readAccent(),
  setAccentTheme: (id) => {
    saveAccent(id);
    switchAccent(id, () => set({ accentTheme: id }));
  },
  animatedBackground: getInitialAnimate(),
  toggleAnimatedBackground: () => set((state) => {
    const next = !state.animatedBackground;
    localStorage.setItem('fileflow_animated_bg', String(next));
    return { animatedBackground: next };
  }),
}));
