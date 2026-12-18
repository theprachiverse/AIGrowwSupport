import type { Config } from "tailwindcss";
import forms from "@tailwindcss/forms";

/**
 * GrowwAI design tokens.
 * Light-first analytics workspace: warm off-white canvas, white surfaces with hairline borders,
 * deep charcoal type and a single emerald accent. Token names are stable (every screen reads them);
 * only the values define the look. Dark mode is a supported alternate polarity.
 */
const SANS = ['"Inter Variable"', "Inter", "system-ui", "sans-serif"];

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
        // Light polarity
        "light-primary": "#047857",
        "light-on-primary": "#FFFFFF",
        "light-primary-container": "#E7F4EE",
        "light-on-primary-container": "#065F46",
        "light-secondary": "#57534E",
        "light-on-secondary": "#FFFFFF",
        "light-secondary-container": "#EFEDE8",
        "light-on-secondary-container": "#36332F",
        "light-surface": "#F7F6F2",
        "light-surface-container": "#FFFFFF",
        "light-surface-container-low": "#F3F1EC",
        "light-on-surface": "#1C1B19",
        "light-on-surface-variant": "#5C5953",
        "light-outline": "#E6E3DC",
        "light-warning": "#B45309",
        "light-on-warning": "#FFFFFF",
        "light-warning-container": "#FBF0D9",
        "light-on-warning-container": "#6B3A07",
        "light-error": "#B91C1C",
        "light-on-error": "#FFFFFF",
        "light-error-container": "#FCEBE8",
        "light-on-error-container": "#8E1B16",
        // Dark polarity
        "dark-primary": "#34D399",
        "dark-on-primary": "#04271B",
        "dark-primary-container": "#10302A",
        "dark-on-primary-container": "#A7F3D0",
        "dark-secondary": "#A8A29E",
        "dark-on-secondary": "#1C1B19",
        "dark-secondary-container": "#26292A",
        "dark-on-secondary-container": "#E7E5E4",
        "dark-surface": "#0E1110",
        "dark-surface-container": "#161A19",
        "dark-surface-container-low": "#1D2221",
        "dark-on-surface": "#ECEBE7",
        "dark-on-surface-variant": "#A3A19A",
        "dark-outline": "#2A2F2D",
        "dark-warning": "#F59E0B",
        "dark-on-warning": "#2A1700",
        "dark-warning-container": "#3A2A0C",
        "dark-on-warning-container": "#FCD98A",
        "dark-error": "#F87171",
        "dark-on-error": "#410004",
        "dark-error-container": "#3F1816",
        "dark-on-error-container": "#FECACA",
      },
      borderRadius: {
        sm: "6px",
        DEFAULT: "10px",
        md: "12px",
        lg: "12px",
        full: "9999px",
      },
      boxShadow: {
        card: "0 1px 2px 0 rgb(28 25 23 / 0.04)",
        "card-hover": "0 2px 8px -2px rgb(28 25 23 / 0.08), 0 1px 2px 0 rgb(28 25 23 / 0.04)",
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
        display: SANS,
        headline: SANS,
        title: SANS,
        body: SANS,
        label: SANS,
        mono: ['"JetBrains Mono Variable"', '"JetBrains Mono"', "ui-monospace", "monospace"],
      },
      fontSize: {
        "display-md": ["30px", { lineHeight: "38px", letterSpacing: "-0.025em", fontWeight: "650" }],
        "display-md-mobile": ["24px", { lineHeight: "32px", letterSpacing: "-0.02em", fontWeight: "650" }],
        "headline-lg": ["22px", { lineHeight: "28px", letterSpacing: "-0.022em", fontWeight: "650" }],
        "headline-md": ["16px", { lineHeight: "24px", letterSpacing: "-0.012em", fontWeight: "600" }],
        "title-md": ["14px", { lineHeight: "22px", letterSpacing: "-0.006em", fontWeight: "600" }],
        "body-md": ["14px", { lineHeight: "22px", letterSpacing: "0px", fontWeight: "400" }],
        "body-sm": ["13px", { lineHeight: "20px", letterSpacing: "0px", fontWeight: "400" }],
        "label-lg": ["13px", { lineHeight: "18px", letterSpacing: "0px", fontWeight: "550" }],
        "label-sm": ["11px", { lineHeight: "16px", letterSpacing: "0.02em", fontWeight: "550" }],
        "mono-sm": ["12px", { lineHeight: "18px", letterSpacing: "0px", fontWeight: "500" }],
        "mono-xs": ["11px", { lineHeight: "16px", letterSpacing: "0px", fontWeight: "500" }],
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
