import { useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { Loader2 } from "lucide-react"

import { Comparison } from "@/components/shared/comparison"
import { Notice } from "@/components/shared/notice"
import { Eyebrow } from "@/components/shared/section-title"
import { Segmented } from "@/components/shared/segmented"
import { SentBadges } from "@/components/shared/sent-badges"
import { SimpleSelect } from "@/components/shared/simple-select"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { api, invoicePdfUrl } from "@/lib/api"
import { navigate } from "@/lib/route"
import type {
  CompareReply,
  EnvName,
  InvoiceReply,
  LineView,
  PlanReply,
  State,
} from "@/lib/types"
import { useAct, useInvoice } from "@/queries/state"

const LinesTable = ({ lines }: { lines: LineView[] }) => (
  <Table>
    <TableHeader>
      <TableRow>
        <TableHead>Name</TableHead>
        <TableHead className="text-right">Qty</TableHead>
        <TableHead className="text-right">Net price</TableHead>
        <TableHead className="text-right">VAT</TableHead>
        <TableHead className="text-right">Net</TableHead>
      </TableRow>
    </TableHeader>
    <TableBody>
      {lines.map((l, i) => (
        <TableRow key={i}>
          <TableCell className="whitespace-normal">{l.name}</TableCell>
          <TableCell className="text-right font-mono">
            {l.quantity} {l.unit}
          </TableCell>
          <TableCell className="text-right font-mono">{l.net_price}</TableCell>
          <TableCell className="text-right font-mono">{l.vat}</TableCell>
          <TableCell className="text-right font-mono">{l.net}</TableCell>
        </TableRow>
      ))}
    </TableBody>
  </Table>
)

export const InvoicePage = ({ st, slug }: { st: State; slug: string }) => {
  const { data, error } = useInvoice(slug)
  if (error) return <Notice text={error.message} />
  if (!data) return <Skeleton className="h-40" />
  return <Detail st={st} slug={slug} data={data} />
}

type Props = { st: State; slug: string; data: InvoiceReply }

const Detail = ({ st, slug, data }: Props) => {
  const act = useAct()
  const inv = data.invoice
  const c = data.correction
  const sentKey = Object.values(data.sent)
    .map((r) => r.sent_at)
    .join()
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,0.9fr)]">
      <div className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <Eyebrow>
              {c ? "Correction" : "Invoice"} ·{" "}
              {inv.language === "pl" ? "Polski" : "English"}
            </Eyebrow>
            <h1 className="font-mono text-2xl font-bold tracking-tight">
              {inv.number}
            </h1>
            <p className="text-sm text-muted-foreground">
              {inv.buyer.name} · issued {inv.issue_date} · due {inv.due_date}
            </p>
            <SentBadges sent={data.summary.sent} />
          </div>
          <div className="flex gap-2">
            <Button
              variant="outline"
              onClick={() =>
                act(async () => {
                  await api.open(inv.number)
                }, "Opened the PDF")
              }
            >
              Open PDF
            </Button>
            <Button
              variant="outline"
              disabled={data.locked}
              title={
                data.locked
                  ? "Already in KSeF: a correction invoice is needed instead"
                  : ""
              }
              onClick={() => navigate(`/edit/${slug}`)}
            >
              Edit
            </Button>
            {!c && Object.keys(data.sent).length > 0 && (
              <Button
                variant="outline"
                disabled={!!data.cannot_correct}
                title={data.cannot_correct ?? ""}
                onClick={() => navigate(`/correct/${slug}`)}
              >
                Correct
              </Button>
            )}
          </div>
        </div>

        {c && (
          <Notice
            kind="info"
            text={[
              `Corrects ${c.original.number} of ${c.original.issue_date} · KSeF ${c.original.ksef_number}`,
              `Reason: ${c.reason}`,
              ...(c.buyer_before
                ? [`Buyer's data changed (was: ${c.buyer_before})`]
                : []),
            ]}
          />
        )}
        {c && (
          <a
            className="block text-sm underline"
            href={`#/invoice/${c.original_slug}`}
          >
            Open {c.original.number}
          </a>
        )}
        {data.corrections.map((k) => (
          <Notice key={k.slug} kind="warn" text={`Corrected by ${k.number}.`} />
        ))}
        {data.corrections.map((k) => (
          <a
            key={k.slug}
            className="block text-sm underline"
            href={`#/invoice/${k.slug}`}
          >
            Open {k.number}
          </a>
        ))}

        <Card>
          <CardContent className="space-y-3">
            {c ? (
              <>
                <Eyebrow>Before · {c.before_gross} gross</Eyebrow>
                <LinesTable lines={c.before} />
                <Eyebrow>After · {c.after_gross} gross</Eyebrow>
                {data.lines.length ? (
                  <LinesTable lines={data.lines} />
                ) : (
                  <p className="text-sm text-muted-foreground">
                    No lines: the whole invoice is cancelled.
                  </p>
                )}
              </>
            ) : (
              <LinesTable lines={data.lines} />
            )}
            <div className="flex items-baseline justify-between border-t pt-3">
              <span className="text-sm text-muted-foreground">
                {c && "difference: "}net {data.totals.net} + VAT{" "}
                {data.totals.vat}
              </span>
              <span className="font-mono text-lg font-bold text-primary">
                {c && (
                  <span className="mr-2 text-sm font-normal text-muted-foreground">
                    {data.totals.refund ? "to refund" : "to pay"}
                  </span>
                )}
                {data.totals.due} {data.totals.currency}
              </span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Checks</CardTitle>
            <Badge
              className="ml-auto"
              variant={data.errors.length ? "destructive" : "secondary"}
            >
              {data.errors.length ? "fix first" : "valid"}
            </Badge>
          </CardHeader>
          {(data.errors.length > 0 || data.warnings.length > 0) && (
            <CardContent className="space-y-2">
              {data.errors.length > 0 && <Notice text={data.errors} />}
              {data.warnings.length > 0 && (
                <Notice kind="warn" text={data.warnings} />
              )}
            </CardContent>
          )}
        </Card>

        <SendPanel st={st} data={data} />
        <ComparePanel st={st} number={inv.number} />
      </div>

      <aside className="lg:sticky lg:top-16 lg:self-start">
        <div className="mb-2">
          <Eyebrow>PDF · {data.pdf.split("/").pop()}</Eyebrow>
        </div>
        <iframe
          key={sentKey}
          title="Invoice PDF"
          src={`${invoicePdfUrl(inv.number)}#view=FitH&toolbar=0`}
          className="h-[calc(100vh-9rem)] min-h-[32rem] w-full rounded-lg border bg-muted"
        />
      </aside>
    </div>
  )
}

/** Pick an environment, review what would be sent, type the confirmation, send. */
const SendPanel = ({ st, data }: { st: State; data: InvoiceReply }) => {
  const qc = useQueryClient()
  const number = data.invoice.number
  // Only prod unless the app runs with --test-envs; then nothing is preselected.
  const multi = st.envs.length > 1
  const [env, setEnv] = useState<EnvName | null>(multi ? null : st.envs[0])
  const [plan, setPlan] = useState<PlanReply | null>(null)
  const [confirm, setConfirm] = useState("")
  const [busy, setBusy] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState("")
  const [result, setResult] = useState<{ ksef: string; log: string[] } | null>(
    null
  )

  const pick = (e: EnvName) => {
    setEnv(e)
    setPlan(null)
    setConfirm("")
    setError("")
    setResult(null)
  }

  const review = async () => {
    if (!env) return
    setBusy(true)
    setError("")
    setResult(null)
    try {
      setPlan(await api.plan(number, env))
      setConfirm("")
    } catch (e) {
      setPlan(null)
      setError((e as Error).message)
    }
    setBusy(false)
  }

  const send = async () => {
    if (!env) return
    setSending(true)
    setError("")
    try {
      const r = await api.send(number, env, confirm)
      setResult({ ksef: r.sent.ksef_number, log: r.log })
      setPlan(null)
      await qc.invalidateQueries()
    } catch (e) {
      setError((e as Error).message)
    }
    setSending(false)
  }

  const hasToken = !!env && st.tokens[env]
  const confirmed = !!plan && confirm.trim() === plan.confirm
  const sentHere = env ? data.sent[env] : undefined
  const label = `${multi ? env : "KSeF"}`

  return (
    <Card>
      <CardHeader>
        <CardTitle>Send to KSeF</CardTitle>
        {multi && (
          <div className="ml-auto">
            <Segmented
              label="Environment"
              value={env}
              onChange={pick}
              options={st.envs.map((e): [EnvName, string] => [e, e])}
            />
          </div>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {env === "prod" && (
          <p className="text-sm text-destructive">
            Production legally issues the invoice. It cannot be undone, only
            corrected.
          </p>
        )}
        {env === "test" && (
          <p className="text-sm text-muted-foreground">
            Test environment: seller, buyer and bank are swapped for fake data.
          </p>
        )}
        {env && !hasToken && (
          <Notice
            kind="warn"
            text={`No ${env} token yet: add it in the terminal.`}
          />
        )}

        {env && sentHere && env !== "test" && (
          <Notice
            kind="ok"
            text={`Already in KSeF ${env}: ${sentHere.ksef_number}`}
          />
        )}
        {env && !(sentHere && env !== "test") && !plan && (
          <Button onClick={review} disabled={busy || data.errors.length > 0}>
            {busy && <Loader2 className="animate-spin" />}
            Review send to {label}
          </Button>
        )}
        {plan && (
          <div className="space-y-3">
            <pre className="overflow-x-auto rounded-lg bg-muted p-3 font-mono text-xs whitespace-pre-wrap">
              {plan.summary}
            </pre>
            <div className="grid gap-1.5">
              <label htmlFor="confirm" className="text-sm">
                Type{" "}
                <code className="rounded bg-muted px-1.5 py-0.5 font-mono">
                  {plan.confirm}
                </code>{" "}
                to send
              </label>
              <div className="flex gap-2">
                <Input
                  id="confirm"
                  className="font-mono"
                  value={confirm}
                  placeholder={plan.confirm}
                  autoComplete="off"
                  spellCheck={false}
                  onChange={(e) => setConfirm(e.target.value)}
                />
                <Button
                  disabled={!confirmed || sending || !hasToken}
                  onClick={send}
                >
                  {sending && <Loader2 className="animate-spin" />}
                  Send to {label}
                </Button>
                <Button
                  variant="ghost"
                  disabled={sending}
                  onClick={() => setPlan(null)}
                >
                  Cancel
                </Button>
              </div>
            </div>
          </div>
        )}
        {error && <Notice text={error} />}
        {result && (
          <Notice
            kind="ok"
            text={[`Accepted by KSeF ${env}: ${result.ksef}`, ...result.log]}
          />
        )}

        {Object.keys(data.sent).length > 0 && (
          <div className="space-y-2 border-t pt-3">
            <Eyebrow>History</Eyebrow>
            {Object.entries(data.sent).map(([e, r]) => (
              <div key={e} className="flex items-center gap-2 text-sm">
                <Badge variant={e === "prod" ? "default" : "secondary"}>
                  {e}
                </Badge>
                <span className="grow font-mono">{r.ksef_number}</span>
                <span className="text-xs text-muted-foreground">
                  {r.sent_at.replace("T", " ").replace("Z", " UTC")}
                </span>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

/** Is this XML shaped like an invoice already in KSeF? */
const ComparePanel = ({ st, number }: { st: State; number: string }) => {
  const first = st.fetched[0]
  const [reference, setReference] = useState(
    first ? `${first.env}/${first.ksef_number}` : ""
  )
  const [result, setResult] = useState<CompareReply | null>(null)
  const [error, setError] = useState("")

  const run = async () => {
    setError("")
    setResult(null)
    const [env, ksef] = reference.split("/")
    try {
      setResult(await api.compare(number, env as EnvName, ksef))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Compare with KSeF</CardTitle>
      </CardHeader>
      <CardContent>
        {st.fetched.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Nothing fetched yet:{" "}
            <a className="underline" href="#/ksef">
              fetch from KSeF
            </a>
            .
          </p>
        ) : (
          <div className="flex gap-2">
            <SimpleSelect
              className="min-w-0 grow"
              value={reference}
              onChange={setReference}
              options={st.fetched.map((f): [string, string] => [
                `${f.env}/${f.ksef_number}`,
                `${f.number} · ${f.issue_date} · ${f.env}`,
              ])}
            />
            <Button variant="outline" onClick={run}>
              Compare
            </Button>
          </div>
        )}
        {error && <Notice className="mt-3" text={error} />}
        {result && <Comparison c={result} />}
      </CardContent>
    </Card>
  )
}
