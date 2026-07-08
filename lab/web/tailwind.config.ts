import type { Config } from 'tailwindcss';

// Tokens are defined as CSS variables in src/index.css; Tailwind maps them to utilities so
// `bg-panel`, `text-muted`, `border-line`, `text-int` etc. resolve to the theme. This keeps a
// single source of truth and makes the light/dark swap a variable change, not a rebuild.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: 'var(--bg)',
        panel: 'var(--panel)',
        panel2: 'var(--panel2)',
        line: 'var(--line)',
        line2: 'var(--line2)',
        ink: 'var(--ink)',
        muted: 'var(--muted)',
        dim: 'var(--dim)',
        int: 'var(--int)',
        batch: 'var(--batch)',
        bgt: 'var(--bgt)',
        accent: 'var(--accent)',
        ok: 'var(--ok)',
        warn: 'var(--warn)',
        hot: 'var(--hot)',
        bad: 'var(--bad)',
      },
      fontFamily: {
        sans: 'var(--font-sans)',
        mono: 'var(--font-mono)',
      },
      borderRadius: { xl2: '11px' },
    },
  },
  plugins: [],
} satisfies Config;
