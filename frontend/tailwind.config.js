/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
      },
      colors: {
        navy: {
          50: "#f1f5fb",
          100: "#e2ebf7",
          200: "#c2d4ec",
          300: "#93b3dc",
          400: "#5d8cc7",
          500: "#3a6db1",
          600: "#2b5595",
          700: "#244579",
          800: "#1d355f",
          900: "#0b1f3a",
          950: "#061428",
        },
        brand: {
          50: "#eef6ff",
          100: "#d9ebff",
          200: "#bcdcff",
          300: "#8ec7ff",
          400: "#59a8ff",
          500: "#3387fb",
          600: "#1d67f0",
          700: "#1551dc",
          800: "#1742b2",
          900: "#193c8c",
        },
      },
      boxShadow: {
        card: "0 1px 2px rgba(16, 24, 40, 0.04), 0 1px 3px rgba(16, 24, 40, 0.08)",
        lift: "0 12px 32px -12px rgba(11, 31, 58, 0.28)",
        sidebar: "4px 0 24px rgba(6, 20, 40, 0.18)",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0", transform: "translateY(4px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "slide-in": {
          from: { transform: "translateX(100%)" },
          to: { transform: "translateX(0)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
      },
      animation: {
        "fade-in": "fade-in 0.25s ease-out",
        "slide-in": "slide-in 0.25s ease-out",
      },
    },
  },
  plugins: [],
};
