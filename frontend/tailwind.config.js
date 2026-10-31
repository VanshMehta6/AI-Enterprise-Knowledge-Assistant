/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#14213D',
        paper: '#F4F6F8',
        line: '#D9DFE7',
        brand: { DEFAULT: '#2B3FD6', dark: '#2231A8', soft: '#E8EBFB' },
        mark: '#FFE98A',
      },
      fontFamily: {
        sans: ['system-ui', '-apple-system', '"Segoe UI"', 'sans-serif'],
        serif: ['Georgia', 'serif'],
      },
    },
  },
  plugins: [],
}
