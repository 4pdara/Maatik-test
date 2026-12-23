import type { Metadata, Viewport } from "next";
import "@fontsource/ibm-plex-sans-hebrew/400.css";
import "@fontsource/ibm-plex-sans-hebrew/500.css";
import "@fontsource/ibm-plex-sans-hebrew/600.css";
import "@fontsource/ibm-plex-sans-hebrew/700.css";
import "@fontsource/frank-ruhl-libre/400.css";
import "@fontsource/frank-ruhl-libre/500.css";
import "@fontsource/frank-ruhl-libre/700.css";
import "./globals.css";
import { MobileNav, NavRail } from "@/components/MobileNav";

export const metadata: Metadata = {
  title: "מעתיק · אתר בדיקה", description: "הגהת תעתוק של כתבי יד",
  // For the picture of a link sent to someone (an invitation): it needs the site's full address.
  metadataBase: new URL("https://pdara-maatik-test--maatik-test-web.us-east.modal.run"),
  openGraph: { title: "מעתיק · אתר בדיקה", description: "הגהת תעתוק של כתבי יד", locale: "he_IL", type: "website" },
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="he" dir="rtl">
      <body>
        <div className="test-site-badge" role="note">אתר בדיקה</div>
        <NavRail />{children}<MobileNav />
      </body>
    </html>
  );
}
