import { Capture } from "@/components/Capture";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import { engineJson } from "@/lib/engine-server";
import type { Manuscript, PageSummary } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function CapturePage({ params, searchParams }: {
  params: Promise<{ slug: string }>; searchParams: Promise<{ shared?: string }>;
}) {
  const { slug } = await params;
  const shared = Math.max(0, Math.min(500, Number((await searchParams).shared) || 0));
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  try {
    const [ms, pages] = await Promise.all([
      engineJson<Manuscript>(`/v1/manuscripts/${slug}`),
      engineJson<PageSummary[]>(`/v1/manuscripts/${slug}/pages`),
    ]);
    // A deleted page keeps its number (it can be restored), so new pages come after it too.
    const next = [...pages.map((p) => p.page), ...(ms.deleted_pages ?? []).map((d) => d.page)].reduce((m, n) => Math.max(m, n), 0) + 1;
    return (
      <>
        <TopBar user={user} back={`/m/${slug}`} title="הוספת עמודים" subtitle={ms.name ?? slug} />
        <main className="gutter max-w-[1000px] py-8 phone:py-5">
          <Capture slug={slug} name={ms.name ?? slug} firstPage={next} shared={shared} />
        </main>
      </>
    );
  } catch (e) {
    return (
      <>
        <TopBar user={user} />
        <main className="gutter py-10"><p className="alert alert-danger">לא הצלחתי לטעון את כתב היד. נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{(e as Error).message}</span></p></main>
      </>
    );
  }
}
