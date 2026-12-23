import { FreshOnReturn } from "@/components/FreshOnReturn";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { DictionaryList, type DictionaryData } from "@/components/DictionaryList";
import { currentUser } from "@/lib/auth-server";
import { engineJson } from "@/lib/engine-server";

export const dynamic = "force-dynamic";

/** The dictionary: words that were added because they are correct, and where the rest of the lexicon comes from. */
export default async function Dictionary() {
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  const asked = Date.now();
  let data: DictionaryData = { words: [], sources: {} };
  let error: string | null = null;
  try { data = await engineJson<DictionaryData>("/v1/dictionary", user.username); } catch (e) { error = (e as Error).message; }
  return (
    <>
      <TopBar user={user} back="/more" title="המילון" />
      <FreshOnReturn id="dictionary" at={error ? undefined : asked} next={["/more"]} />
      <main className="gutter grid max-w-[720px] gap-6 py-8 phone:py-5">
        <h1 className="title phone:hidden m-0">המילון</h1>
        {error ? <p className="alert alert-danger">לא הצלחתי לקרוא את המילון. נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{error}</span></p>
               : <DictionaryList key={`${data.words.length}.${data.approved?.words.length}.${data.approved?.removed?.length}`} initial={data} />}
      </main>
    </>
  );
}
