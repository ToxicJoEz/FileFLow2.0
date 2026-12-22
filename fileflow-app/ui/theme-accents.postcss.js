/*
 * Accent themes, generated at build time.
 *
 * The app's look is written in purple. For every CSS declaration that uses a purple/violet
 * colour, this plugin adds a copy of the rule for each extra theme, with the colour turned
 * to that theme's hue (in OKLCH, so lightness and contrast stay the same). The copy sits
 * right after the original and is wrapped in :where(...), so it has exactly the original's
 * specificity and cascade position: anything that overrode the purple rule still wins.
 *
 * Switching theme = setting <html data-accent="emerald|ocean">. Purple needs no attribute.
 * Gold, status colours, pinks and data colours (the "Standard" search colour) are untouched.
 * The login screen and startup splash keep their own look. The shared background (.app-bg)
 * is themed from its own data-accent instead of <html>'s.
 */

// Target hue (OKLCH degrees) for the app's main purple (most of the purples sit at 295-315).
const BASE_HUE = 300;
export const THEMES = { emerald: 162, ocean: 240 };

const HUE_MIN = 268; // violet / indigo-violet
const HUE_MAX = 340; // up to magenta-purple, stops before pink
const MIN_CHROMA = 0.012; // ignore greys and near-black
const SKIP_SELECTOR = /(^|[\s,>+~(])\.(login|aurora|splash)\b|\.app-screen\b/;
const SKIP_PROPS = new Set(['--db-standard', '--al-standard']);
const SKIP_PROP_PREFIX = '--toastify';

/* ---------- colour maths (sRGB <-> OKLCH) ---------- */
const toLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const toGamma = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);

function rgbToOklch(r, g, b) {
  const lr = toLinear(r / 255), lg = toLinear(g / 255), lb = toLinear(b / 255);
  const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
  const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
  const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  const C = Math.hypot(A, B);
  let H = (Math.atan2(B, A) * 180) / Math.PI;
  if (H < 0) H += 360;
  return { L, C, H };
}

function oklchToRgb(L, C, H) {
  const h = (H * Math.PI) / 180;
  const A = C * Math.cos(h), B = C * Math.sin(h);
  const l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3;
  const m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3;
  const s = (L - 0.0894841775 * A - 1.291485548 * B) ** 3;
  const r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s;
  const g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s;
  const b = -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s;
  return [r, g, b].map(toGamma);
}

function inGamut(rgb) { return rgb.every((v) => v >= -0.0005 && v <= 1.0005); }

function rotate(r, g, b, targetHue) {
  const { L, C, H } = rgbToOklch(r, g, b);
  if (C < MIN_CHROMA || H < HUE_MIN || H > HUE_MAX) return null;
  const newH = (H - BASE_HUE + targetHue + 360) % 360;
  // Dark surfaces keep a calmer tint than the purple they came from.
  let c = L < 0.35 ? C * 0.72 : C;
  let rgb = oklchToRgb(L, c, newH);
  while (!inGamut(rgb) && c > 0) { c -= 0.004; rgb = oklchToRgb(L, Math.max(c, 0), newH); }
  return rgb.map((v) => Math.round(Math.min(1, Math.max(0, v)) * 255));
}

/* ---------- find colours in a value ---------- */
const COLOR_RE = /#([0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{4}|[0-9a-f]{3})\b|rgba?\(\s*(\d{1,3}(?:\.\d+)?)[\s,]+(\d{1,3}(?:\.\d+)?)[\s,]+(\d{1,3}(?:\.\d+)?)\s*(?:[,/]\s*([\d.]+%?))?\s*\)/gi;

const hex2 = (n) => n.toString(16).padStart(2, '0');

function convertValue(value, targetHue) {
  let changed = false;
  const out = value.replace(COLOR_RE, (match, hex, r, g, b, a) => {
    let rgb; let alpha = null; let isHex = false;
    if (hex) {
      isHex = true;
      let h = hex.toLowerCase();
      if (h.length <= 4) h = [...h].map((ch) => ch + ch).join('');
      rgb = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
      if (h.length === 8) alpha = h.slice(6, 8);
    } else {
      rgb = [r, g, b].map(Number);
      alpha = a ?? null;
    }
    const next = rotate(rgb[0], rgb[1], rgb[2], targetHue);
    if (!next) return match;
    changed = true;
    if (isHex) return `#${next.map(hex2).join('')}${alpha ?? ''}`;
    return alpha == null ? `rgb(${next.join(', ')})` : `rgba(${next.join(', ')}, ${alpha})`;
  });
  return changed ? out : null;
}

function scopeSelector(selector, theme) {
  const attr = `[data-accent="${theme}"]`;
  return selector.split(',').map((part) => {
    const s = part.trim();
    if (s.startsWith(':root')) return `:root${attr}${s.slice(5)}`;
    if (/^html\b/.test(s)) return `html${attr}${s.slice(4)}`;
    // The shared app background carries its own data-accent, so it is themed even on the
    // login screen and never changes colour mid-transition (see components/AppBackground.jsx).
    if (/^\.app-bg\b/.test(s)) return `.app-bg:where(${attr})${s.slice(7)}`;
    return `:where(:root${attr}) ${s}`;
  }).join(', ');
}

function insideKeyframes(node) {
  for (let p = node.parent; p; p = p.parent) {
    if (p.type === 'atrule' && /keyframes$/i.test(p.name)) return true;
  }
  return false;
}

const plugin = () => ({
  postcssPlugin: 'fileflow-theme-accents',
  OnceExit(root) {
    const rules = [];
    root.walkRules((rule) => { rules.push(rule); });
    for (const rule of rules) {
      if (insideKeyframes(rule) || SKIP_SELECTOR.test(rule.selector)) continue;
      const decls = rule.nodes.filter((n) => n.type === 'decl' && !SKIP_PROPS.has(n.prop) && !n.prop.startsWith(SKIP_PROP_PREFIX));
      if (!decls.length) continue;
      let anchor = rule;
      for (const [theme, hue] of Object.entries(THEMES)) {
        const converted = [];
        for (const d of decls) {
          const v = convertValue(d.value, hue);
          if (v) converted.push(d.clone({ value: v }));
        }
        if (!converted.length) continue;
        const copy = rule.clone({ selector: scopeSelector(rule.selector, theme), nodes: [] });
        copy.append(converted);
        anchor.after(copy);
        anchor = copy;
      }
    }
  },
});
plugin.postcss = true;
export default plugin;
