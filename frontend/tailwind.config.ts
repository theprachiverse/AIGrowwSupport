import type { Config } from "tailwindcss";
import forms from "@tailwindcss/forms";

/**
 * Design language: a field ledger. Warm paper, forest-green ink, one vermilion "stamp" accent.
 * Token names (light-* / dark-*) are kept so every component restyles from here; only the values changed.
 */
const config: Config = {
  darkMode: "class",
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        "groww-emerald": "#1E5A45",
        "groww-emerald-dark": "#8FD1A8",
        "indigo-accent": "#B8452A",
        "indigo-accent-dark": "#F0906F",
        // Day: paper and ink
        "light-primary": "#1E5A45",
        "light-on-primary": "#F7F2E6",
        "light-primary-container": "#D3E6D7",
        "light-on-primary-container": "#0F3326",
        "light-secondary": "#B8452A",
        "light-on-secondary": "#FFFFFF",
        "light-secondary-container": "#F5D9CE",
        "light-on-secondary-container": "#6E2412",
        "light-surface": "#F3EEE3",
        "light-surface-container": "#FBF8F1",
        "light-surface-container-low": "#EAE3D3",
        "light-on-surface": "#1D2620",
        "light-on-surface-variant": "#566058",
        "light-outline": "#D3C9B2",
        "light-warning": "#B7791F",
        "light-on-warning": "#2A1700",
        "light-warning-container": "#F3E2B8",
        "light-on-warning-container": "#5C3A05",
        "light-error": "#A62F2F",
        "light-on-error": "#FFFFFF",
        "light-error-container": "#F4D4CF",
        "light-on-error-container": "#6E1414",
        // Night: the same ledger under a desk lamp
        "dark-primary": "#8FD1A8",
        "dark-on-primary": "#0C2A1B",
        "dark-primary-container": "#1F4A38",
        "dark-on-primary-container": "#CDEBD6",
        "dark-secondary": "#F0906F",
        "dark-on-secondary": "#3A1307",
        "dark-secondary-container": "#5A2A1B",
        "dark-on-secondary-container": "#FADBCF",
        "dark-surface": "#101511",
        "dark-surface-container": "#171E19",
        "dark-surface-container-low": "#202922",
        "dark-on-surface": "#EAE4D3",
        "dark-on-surface-variant": "#A9AB9C",
        "dark-outline": "#2F3A31",
        "dark-warning": "#E3B04B",
        "dark-on-warning": "#2A1700",
        "dark-warning-container": "#4A3611",
        "dark-on-warning-container": "#F5E2B5",
        "dark-error": "#F08A80",
        "dark-on-error": "#410004",
        "dark-error-container": "#5A1D1A",
        "dark-on-error-container": "#F9D5D1",
      },
      borderRadius: {
        sm: "2px",
        DEFAULT: "4px",
        md: "6px",
        lg: "10px",
        full: "9999px",
      },
      boxShadow: {
        stamp: "3px 3px 0 0 rgb(29 38 32 / 0.14)",
        "stamp-dark": "3px 3px 0 0 rgb(0 0 0 / 0.45)",
      },
      spacing: {
        "gutter-xs": "4px",
        "gutter-sm": "8px",
        "gutter-md": "16px",
        "gutter-lg": "24px",
        "gutter-xl": "32px",
        section: "40px",
        "page-margin": "24px",
      },
      fontFamily: {
        display: ['"Fraunces Variable"', "Georgia", "serif"],
        headline: ['"Fraunces Variable"', "Georgia", "serif"],
        title: ['"Fraunces Variable"', "Georgia", "serif"],
        body: ['"Instrument Sans Variable"', "system-ui", "sans-serif"],
        label: ['"Instrument Sans Variable"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono Variable"', "ui-monospace", "monospace"],
      },
      fontSize: {
        "display-md": ["34px", { lineHeight: "40px", letterSpacing: "-0.02em", fontWeight: "600" }],
        "display-md-mobile": ["26px", { lineHeight: "32px", letterSpacing: "-0.015em", fontWeight: "600" }],
        "headline-lg": ["27px", { lineHeight: "32px", letterSpacing: "-0.02em", fontWeight: "600" }],
        "headline-md": ["19px", { lineHeight: "26px", letterSpacing: "-0.012em", fontWeight: "600" }],
        "title-md": ["15.5px", { lineHeight: "22px", letterSpacing: "-0.005em", fontWeight: "560" }],
        "body-md": ["14.5px", { lineHeight: "23px", letterSpacing: "0px", fontWeight: "400" }],
        "body-sm": ["13.5px", { lineHeight: "21px", letterSpacing: "0px", fontWeight: "400" }],
        "label-lg": ["13.5px", { lineHeight: "18px", letterSpacing: "0.005em", fontWeight: "600" }],
        "label-sm": ["11.5px", { lineHeight: "16px", letterSpacing: "0.04em", fontWeight: "600" }],
        "mono-sm": ["12px", { lineHeight: "18px", letterSpacing: "0px", fontWeight: "500" }],
        "mono-xs": ["11px", { lineHeight: "16px", letterSpacing: "0.02em", fontWeight: "500" }],
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(8px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "stamp-in": {
          "0%": { opacity: "0", transform: "scale(1.25) rotate(-6deg)" },
          "60%": { opacity: "1", transform: "scale(0.96) rotate(-2deg)" },
          "100%": { opacity: "1", transform: "scale(1) rotate(-2deg)" },
        },
      },
      animation: {
        "fade-up": "fade-up 420ms cubic-bezier(0.2, 0, 0, 1) both",
        "stamp-in": "stamp-in 360ms cubic-bezier(0.2, 0, 0, 1) both",
      },
      transitionDuration: {
        "state-change": "120ms",
        "surface-enter": "220ms",
        "surface-exit": "150ms",
      },
      transitionTimingFunction: {
        "state-change": "ease-out",
        "surface-enter": "cubic-bezier(0.2, 0, 0, 1)",
        "surface-exit": "cubic-bezier(0.3, 0, 1, 1)",
      },
    },
  },
  plugins: [forms],
};

export default config;
