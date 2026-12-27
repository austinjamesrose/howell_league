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
      boxShadow: {
        'glow-gold': '0 0 20px rgba(245, 166, 35, 0.3)',
        'glow-gold-lg': '0 0 30px rgba(245, 166, 35, 0.4)',
        'glow-danger': '0 0 20px rgba(255, 71, 87, 0.3)',
        'glow-danger-lg': '0 0 40px rgba(255, 71, 87, 0.5)',
      },
      animation: {
        'pulse-gold': 'goldPulse 2s ease-in-out infinite',
        'pulse-danger': 'dangerPulse 2s ease-in-out infinite',
        'scanline': 'scanline 8s linear infinite',
        'fade-up': 'fadeUp 0.3s ease-out both',
      },
      keyframes: {
        goldPulse: {
          '0%, 100%': { boxShadow: '0 0 20px rgba(245, 166, 35, 0.2)' },
          '50%': { boxShadow: '0 0 30px rgba(245, 166, 35, 0.4)' },
        },
        dangerPulse: {
          '0%, 100%': { boxShadow: '0 0 20px rgba(255, 71, 87, 0.3)' },
          '50%': { boxShadow: '0 0 40px rgba(255, 71, 87, 0.5)' },
        },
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
