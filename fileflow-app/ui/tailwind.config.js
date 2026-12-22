/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        bg: 'var(--bg)',
        'bg-1': 'var(--bg-1)',
        'bg-2': 'var(--bg-2)',
        'bg-3': 'var(--bg-3)',
        surface: 'var(--surface)',
        'surface-2': 'var(--surface-2)',
        'surface-3': 'var(--surface-3)',
        border: 'var(--border)',
        'border-2': 'var(--border-2)',
        'border-3': 'var(--border-3)',
        gold: {
          DEFAULT: 'var(--gold)',
          2: 'var(--gold-2)',
          3: 'var(--gold-3)',
          dim: 'var(--gold-dim)',
          glow: 'var(--gold-glow)',
        },
        purple: {
          DEFAULT: 'var(--purple)',
          2: 'var(--purple-2)',
          3: 'var(--purple-3)',
          dim: 'var(--purple-dim)',
          glow: 'var(--purple-glow)',
        },
        text: {
          DEFAULT: 'var(--text)',
          2: 'var(--text-2)',
          3: 'var(--text-3)',
          4: 'var(--text-4)',
        },
        green: {
          DEFAULT: 'var(--green)',
          dim: 'var(--green-dim)',
        },
        red: {
          DEFAULT: 'var(--red)',
          dim: 'var(--red-dim)',
        },
      },
      fontFamily: {
        sans: ['var(--sans)'],
        mono: ['var(--mono)'],
        display: ['var(--display)'],
      },
      borderRadius: {
        DEFAULT: 'var(--radius)',
        lg: 'var(--radius-lg)',
        xl: 'var(--radius-xl)',
      }
    },
  },
  plugins: [],
}
