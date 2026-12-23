import type { MetadataRoute } from "next";

/** What the browser makes of the site when it is put on the desktop or the home screen: its name and icon. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "מעתיק · אתר בדיקה", short_name: "מעתיק בדיקה", description: "הגהת תעתוק של כתבי יד", lang: "he", dir: "rtl",
    id: "/", start_url: "/", display: "standalone", background_color: "#f4efe6", theme_color: "#f4efe6",
    icons: [
      { src: "/icons/192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/512.png", sizes: "512x512", type: "image/png" },
      { src: "/icons/512-maskable.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
