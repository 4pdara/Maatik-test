"use client";

import { CrashScreen } from "@/components/CrashScreen";

/** An error in the layout itself (the navigation): the whole page is replaced. */
export default function GlobalError({ error }: { error: Error & { digest?: string } }) {
  return (
    <html lang="he" dir="rtl">
      <body><CrashScreen error={error} /></body>
    </html>
  );
}
