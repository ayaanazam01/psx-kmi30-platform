/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        psx: {
          dark: '#0a0e17',
          card: '#111827',
          border: '#1f2937',
          accent: '#10b981',
          danger: '#f43f5e',
          warning: '#f59e0b',
          muted: '#9ca3af'
        }
      }
    },
  },
  plugins: [],
}

