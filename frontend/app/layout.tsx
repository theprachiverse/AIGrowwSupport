import type { Metadata } from "next";
import React from "react";
import { AppShell } from "@/components/AppShell";
import { Providers } from "@/components/Providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "GrowwAI desk: support answers and the weekly pulse",
  description:
    "The support team's desk for mutual-fund answers drafted from official sources, the weekly product pulse from Play Store reviews, and approvals that only ever act on exactly what you reviewed.",
};

const themeInitScript = `
(function() {
  try {
    var mode = localStorage.getItem('growwai-theme');
    if (mode === 'dark') document.documentElement.classList.add('dark');
  } catch (e) {}
})();
`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
    >
      <head>
        {/* eslint-disable-next-line @next/next/no-page-custom-font */}
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap"
        />
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body className="bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface font-body antialiased selection:bg-light-primary-container dark:selection:bg-dark-primary-container selection:text-light-on-primary-container dark:selection:text-dark-on-primary-container">
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
