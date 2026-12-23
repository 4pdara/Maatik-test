import type { Metadata, Viewport } from "next";
import "@fontsource/ibm-plex-sans-hebrew/400.css";
import "@fontsource/ibm-plex-sans-hebrew/500.css";
import "@fontsource/ibm-plex-sans-hebrew/600.css";
import "@fontsource/ibm-plex-sans-hebrew/700.css";
import "@fontsource/frank-ruhl-libre/400.css";
import "@fontsource/frank-ruhl-libre/500.css";
import "@fontsource/frank-ruhl-libre/700.css";
import "./globals.css";
import { AheadReady } from "@/components/AheadLink";
import { MobileNav, NavRail } from "@/components/MobileNav";

export const metadata: Metadata = { title: "מעתיק · אתר בדיקה", description: "הגהת תעתוק של כתבי יד" };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="he" dir="rtl">
      <body>
        <div className="test-site-badge" role="note">אתר בדיקה</div>
        <AheadReady /><NavRail />{children}<MobileNav />
      </body>
    </html>
  );
}
