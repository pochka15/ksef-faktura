import { useEffect } from "react"

import { AppHeader } from "@/components/app-header"
import { Notice } from "@/components/shared/notice"
import { Skeleton } from "@/components/ui/skeleton"
import { EditorPage } from "@/pages/editor-page"
import { InvoicePage } from "@/pages/invoice-page"
import { InvoicesPage } from "@/pages/invoices-page"
import { KsefPage } from "@/pages/ksef-page"
import { useRoute } from "@/lib/route"
import type { State } from "@/lib/types"
import { useAppState } from "@/queries/state"

const Page = ({ st }: { st: State }) => {
  const { page, slug } = useRoute()
  switch (page) {
    case "":
      return <InvoicesPage st={st} />
    case "new":
      return <EditorPage key="new" st={st} mode="new" slug="" />
    case "edit":
      return <EditorPage key={`edit-${slug}`} st={st} mode="edit" slug={slug} />
    case "correct":
      return (
        <EditorPage
          key={`correct-${slug}`}
          st={st}
          mode="correct"
          slug={slug}
        />
      )
    case "invoice":
      return <InvoicePage key={slug} st={st} slug={slug} />
    case "ksef":
      return <KsefPage st={st} />
    default:
      return (
        <p>
          Nothing here.{" "}
          <a className="underline" href="#/">
            Invoices
          </a>
        </p>
      )
  }
}

const App = () => {
  const { page, slug } = useRoute()
  const { data: st, error } = useAppState()
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [page, slug])
  return (
    <>
      <AppHeader st={st} page={page} />
      <main className="mx-auto max-w-6xl space-y-4 px-4 py-5">
        {error && <Notice text={error.message} />}
        {!st && !error && <Skeleton className="h-40" />}
        {st && st.config_problems.length > 0 && (
          <Notice
            kind="warn"
            text={`config.json: ${st.config_problems.join("; ")}`}
          />
        )}
        {st && <Page st={st} />}
      </main>
    </>
  )
}

export default App
