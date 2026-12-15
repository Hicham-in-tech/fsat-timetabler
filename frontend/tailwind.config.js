/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "rgb(var(--bg) / <alpha-value>)",
        card: "rgb(var(--card) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)",
        fg: "rgb(var(--fg) / <alpha-value>)",
        muted: "rgb(var(--muted) / <alpha-value>)",
        soft: "rgb(var(--soft) / <alpha-value>)",
        primary: "rgb(var(--primary) / <alpha-value>)",
        accent: "#FFD84A",
        ink: "#101418",
        ok: "#16A34A",
        warn: "#F59E0B",
        bad: "#DC2626",
        info: "#0EA5E9",
      },
      borderRadius: { DEFAULT: "10px", md: "8px" },
      fontFamily: {
        sans: ["Manrope Variable", "Segoe UI", "system-ui", "Noto Sans Arabic", "sans-serif"],
        mono: ["JetBrains Mono", "Cascadia Code", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
