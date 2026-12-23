import type { NextConfig } from "next";

const config: NextConfig = {
  // The editor runs locally in the prototype; no image optimisation service.
  images: { unoptimized: true },
  poweredByHeader: false,
  // A self-contained server (node .next/standalone/server.js) for the deployed site on Modal.
  output: "standalone",
  // How long the browser keeps a screen that was brought ahead (AheadLink.tsx): proofreading one page
  // takes longer than the default 5 minutes, and a tab stays open all day. Each such screen is shown at
  // once and asks for fresh data then (FreshOnReturn.tsx).
  experimental: { staleTimes: { static: 86400 } },
};

export default config;
