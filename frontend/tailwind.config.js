/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./*.html", "./js/**/*.js"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter",
          "Segoe UI",
          "system-ui",
          "-apple-system",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
        ],
      },
      colors: {
        navy: {
          50: "#f1f4f9",
          100: "#dfe6f1",
          200: "#c1cee3",
          300: "#94aacd",
          400: "#6380b2",
          500: "#426199",
          600: "#314c7f",
          700: "#283d67",
          800: "#1f2f50",
          900: "#16223b",
          950: "#0d1526",
        },
        profit: {
          50: "#ecfdf5",
          100: "#d1fae5",
          200: "#a7f3d0",
          500: "#10b981",
          600: "#059669",
          700: "#047857",
          800: "#065f46",
        },
        coral: {
          50: "#fff3f1",
          100: "#ffe3de",
          200: "#ffc9c0",
          400: "#fb7a68",
          500: "#f2543f",
          600: "#de3a25",
          700: "#bb2d1b",
          800: "#9a281a",
        },
      },
      boxShadow: {
        card: "0 1px 2px rgba(15, 23, 42, 0.06), 0 1px 3px rgba(15, 23, 42, 0.08)",
      },
      keyframes: {
        "toast-in": {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: {
        "toast-in": "toast-in 160ms ease-out",
      },
    },
  },
  plugins: [],
};
