import type { Config } from 'tailwindcss';

// Semantic design tokens live as CSS variables in src/index.css (per-theme RGB channels).
// Every color here uses the `rgb(var(--x-rgb) / <alpha-value>)` form so opacity modifiers
// work, e.g. `bg-interactive/20`. Legacy short names + a shadcn shim are aliased to the same
// channels so existing utilities keep working. Adding a theme = one [data-theme] block in CSS.
const token = (name: string) => `rgb(var(--${name}-rgb) / <alpha-value>)`;

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // semantic tokens
        bg: token('bg'),
        surface: token('surface'),
        'surface-2': token('surface-2'),
        overlay: token('overlay'),
        border: token('border'),
        'border-strong': token('border-strong'),
        text: token('text'),
        'text-muted': token('text-muted'),
        'text-dim': token('text-dim'),
        interactive: token('interactive'),
        batch: token('batch'),
        controller: token('controller'),
        'background-tier': token('background-tier'),
        success: token('success'),
        warning: token('warning'),
        hot: token('hot'),
        danger: token('danger'),

        // legacy short-name aliases (existing utilities keep working)
        panel: token('surface'),
        panel2: token('surface-2'),
        glass: token('overlay'),
        line: token('border'),
        line2: token('border-strong'),
        ink: token('text'),
        muted: token('text-muted'),
        dim: token('text-dim'),
        int: token('interactive'),
        accent: token('controller'),
        bgt: token('background-tier'),
        ok: token('success'),
        warn: token('warning'),
        bad: token('danger'),

        // shadcn-scaffold shim (Button/Pill etc. until rewritten off these names)
        secondary: token('surface-2'),
        'secondary-foreground': token('text'),
        'accent-foreground': token('text'),
        background: token('bg'),
        foreground: token('text'),
        'muted-foreground': token('text-muted'),
        input: token('border'),
        ring: token('interactive'),
        primary: token('interactive'),
        'primary-foreground': token('bg'),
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
