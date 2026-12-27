/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Backgrounds
        dark: {
          primary: '#0D0D0D',
          surface: '#1A1A1A',
          elevated: '#242424',
        },
        // Brand
        gold: {
          DEFAULT: '#D6A54A',
          dim: '#A67F35',
          bright: '#E6BE73',
        },
        // Semantic
        danger: {
          DEFAULT: '#E0726A',
          dim: '#A84A44',
        },
        success: {
          DEFAULT: '#7DB891',
          dim: '#4F8A66',
        },
        // Medals
        silver: '#C0C0C0',
        bronze: '#CD7F32',
        // Borders
        border: {
          subtle: '#2A2A2A',
          DEFAULT: '#3A3A3A',
        },
        // Text
        text: {
          primary: '#FFFFFF',
          secondary: '#CFCAC1',
          muted: '#ABA69C',
        },
      },
      fontFamily: {
        // One family, two widths: condensed for headings and labels, normal for text.
        display: [['Archivo', 'sans-serif'], { fontVariationSettings: '"wdth" 75' }],
        body: [['Archivo', 'system-ui', 'sans-serif'], { fontVariationSettings: '"wdth" 100' }],
        mono: ['IBM Plex Mono', 'monospace'],
      },
      animation: {
        'scanline': 'scanline 8s linear infinite',
        'fade-up': 'fadeUp 0.3s ease-out both',
      },
      keyframes: {
        fadeUp: {
          '0%': { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        scanline: {
          '0%': { transform: 'translateY(-100%)' },
          '100%': { transform: 'translateY(100%)' },
        },
      },
    },
  },
  plugins: [],
}
