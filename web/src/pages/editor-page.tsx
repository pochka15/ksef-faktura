import { useState } from "react"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { Loader2, Plus, X } from "lucide-react"

import { Eyebrow } from "@/components/shared/section-title"
import { Field } from "@/components/shared/field"
import { Notice } from "@/components/shared/notice"
import { Segmented } from "@/components/shared/segmented"
import { SimpleSelect } from "@/components/shared/simple-select"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { useDebounced } from "@/hooks/use-debounced"
import { useObjectUrl } from "@/hooks/use-object-url"
import { api } from "@/lib/api"
import { navigate } from "@/lib/route"
import type { Form, FormLine, InvoiceReply, Line, State } from "@/lib/types"
import { cn, tw } from "@/lib/utils"
import { useAct, useInvoice } from "@/queries/state"

const blankLine = (): FormLine => ({
  name: "",
  quantity: "",
  unit: "",
  net_price: "",
  vat: "23",
  pkwiu: null,
})

const blankForm = (): Form => ({
  buyer: null,
  language: null,
  number: null,
  issue_date: null,
  sale_date: null,
  due_date: null,
  place: null,
  currency: null,
  exchange_rate: null,
  lines: [blankLine()],
  replaces: null,
  corrects: null,
  reason: null,
})

/** Typed text as the invoice's language writes it: a decimal comma for Polish. */
const typed = (value: string, lang: string) =>
  lang === "pl" ? value.replace(".", ",") : value

const toRow = (l: Line, lang: string): FormLine => ({
  name: l.name,
  quantity: typed(l.quantity, lang),
  unit: l.unit,
  net_price: typed(l.net_price, lang),
  vat: l.vat,
  pkwiu: l.pkwiu,
})

/** A correction starts from the original's lines; everything else defaults to the original's on the server. */
const correctionForm = ({ invoice }: InvoiceReply): Form => ({
  ...blankForm(),
  language: invoice.language,
  lines: invoice.lines.map((l) => toRow(l, invoice.language)),
  corrects: invoice.number,
  reason: "",
})

/** The saved invoice as the form that would produce it again. */
const editForm = ({ invoice }: InvoiceReply): Form => {
  const fx = invoice.exchange_rate
  const c = invoice.correction
  return {
    // null keeps the buyer exactly as saved on the invoice; picking one from config replaces it.
    buyer: null,
    language: invoice.language,
    number: invoice.number,
    issue_date: invoice.issue_date,
    sale_date: invoice.sale_date,
    due_date: invoice.due_date,
    place: invoice.place ?? null,
    currency: invoice.currency,
    exchange_rate: fx
      ? {
          rate: typed(fx.rate, invoice.language),
          table: fx.table,
          date: fx.date,
        }
      : null,
    lines: invoice.lines.map((l) => toRow(l, invoice.language)),
    replaces: invoice.number,
    corrects: c?.original.number ?? null,
    reason: c?.reason ?? null,
  }
}

type Mode = "new" | "edit" | "correct"

type PageProps = { st: State; mode: Mode; slug: string }

/** Loads the invoice being edited or corrected, then hands the form its starting point. */
export const EditorPage = ({ st, mode, slug }: PageProps) => {
  const stored = useInvoice(mode === "new" ? "" : slug)
  if (mode === "new") {
    return <EditorForm st={st} mode={mode} slug="" initial={blankForm()} />
  }
  if (stored.error) return <Notice text={stored.error.message} />
  if (!stored.data) return <Skeleton className="h-40" />
  const initial =
    mode === "edit" ? editForm(stored.data) : correctionForm(stored.data)
  return <EditorForm st={st} mode={mode} slug={slug} initial={initial} />
}

const lineGrid = tw`
  grid grid-cols-3 items-center gap-1.5
  sm:grid-cols-[minmax(0,1fr)_3.75rem_4rem_5.5rem_4.5rem_5.5rem_1.75rem]
`

const vatOptions: [string, string][] = [
  ["23", "23%"],
  ["8", "8%"],
  ["5", "5%"],
  ["np I", "np I"],
  ["np II", "np II"],
]

type FormProps = PageProps & { initial: Form }

const EditorForm = ({ st, mode, slug, initial }: FormProps) => {
  const act = useAct()
  const [form, setForm] = useState(initial)
  const [saving, setSaving] = useState(false)
  const [rateBusy, setRateBusy] = useState(false)
  const patch = (p: Partial<Form>) => setForm((f) => ({ ...f, ...p }))
  const setLine = (i: number, p: Partial<FormLine>) =>
    setForm((f) => ({
      ...f,
      lines: f.lines.map((l, j) => (j === i ? { ...l, ...p } : l)),
    }))

  // Numbers and checks quickly, the PDF a little later.
  const quick = useDebounced(form, 150)
  const slow = useDebounced(form, 650)
  const draft = useQuery({
    queryKey: ["draft", quick],
    queryFn: () => api.draft(quick),
    placeholderData: keepPreviousData,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  })
  const pdf = useQuery({
    queryKey: ["draft-pdf", slow],
    queryFn: () => api.draftPdf(slow),
    placeholderData: keepPreviousData,
    refetchOnWindowFocus: false,
    gcTime: 0,
    staleTime: Infinity,
  })

  const preview = draft.data
  const inv = preview?.invoice
  const isCorrection = !!form.corrects
  const lang = form.language ?? inv?.language ?? st.language
  const cur = form.currency ?? inv?.currency ?? "PLN"
  const hasLines = form.lines.some((l) => l.name.trim())
  const clash =
    preview?.exists && form.replaces !== inv?.number ? inv?.number : null
  // Not while the numbers shown still belong to the previous keystroke.
  const canSave =
    !!preview &&
    !draft.isPlaceholderData &&
    !preview.errors.length &&
    (hasLines || isCorrection) &&
    !clash &&
    !saving
  // "" = the buyer as saved on the invoice being edited, or as on the corrected original.
  const keptFrom = form.replaces ?? form.corrects
  const buyerKey = form.buyer ?? (keptFrom ? "" : (st.default_buyer ?? ""))

  const getRate = async () => {
    setRateBusy(true)
    await act(async () => {
      const saleDate = form.sale_date ?? inv?.sale_date
      if (!saleDate) throw new Error("no sale date")
      const r = await api.nbp(cur, saleDate)
      patch({ exchange_rate: { rate: r.rate, table: r.table, date: r.date } })
    }, "")
    setRateBusy(false)
  }
  const setRate = (p: Partial<NonNullable<Form["exchange_rate"]>>) =>
    patch({
      exchange_rate: {
        rate: "",
        table: "",
        date: "",
        ...form.exchange_rate,
        ...p,
      },
    })

  const save = async () => {
    setSaving(true)
    let target = ""
    const ok = await act(
      async () => {
        target = (await api.save(form)).invoice.slug
      },
      `Saved ${inv?.number ?? ""}`
    )
    setSaving(false)
    if (ok) navigate(`/invoice/${target}`)
  }

  const back = mode === "new" ? "/" : `/invoice/${slug}`
  const title = isCorrection
    ? `Correction of ${form.corrects}`
    : mode === "edit"
      ? "Edit invoice"
      : "New invoice"

  const dateField = (
    label: string,
    key: "issue_date" | "sale_date" | "due_date"
  ) => (
    <Field
      label={label}
      type="date"
      value={form[key] ?? inv?.[key] ?? ""}
      set={form[key] !== null}
      reset={() => patch({ [key]: null })}
      onChange={(v) => patch({ [key]: v || null })}
    />
  )

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,0.8fr)]">
      <div className="space-y-4">
        <div>
          <Eyebrow>{title}</Eyebrow>
          <h1 className="font-mono text-2xl font-bold tracking-tight">
            {inv?.number ?? "…"}
          </h1>
        </div>

        <Card>
          <CardHeader>
            <CardTitle>Details</CardTitle>
            <div className="ml-auto">
              <Segmented
                label="Language"
                value={lang}
                onChange={(l) => patch({ language: l })}
                options={[
                  ["pl", "Polski"],
                  ["en", "English"],
                ]}
              />
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              {isCorrection && (
                <div className="grid gap-1.5 sm:col-span-2">
                  <Label>Reason for the correction</Label>
                  <Input
                    value={form.reason ?? ""}
                    placeholder="Błędna liczba godzin"
                    onChange={(e) => patch({ reason: e.target.value })}
                  />
                </div>
              )}
              <div className="grid gap-1.5 sm:col-span-2">
                <Label>Buyer</Label>
                <SimpleSelect
                  className="w-full"
                  value={buyerKey}
                  onChange={(v) => patch({ buyer: v || null })}
                  options={[
                    ...(keptFrom
                      ? [["", `As on ${keptFrom}`] as [string, string]]
                      : []),
                    ...st.buyers.map((b): [string, string] => [
                      b.key,
                      `${b.name} · ${b.nip}`,
                    ]),
                  ]}
                />
              </div>
              <Field
                label="Number"
                mono
                value={form.number ?? inv?.number ?? ""}
                set={form.number !== null}
                reset={() => patch({ number: null })}
                onChange={(v) => patch({ number: v || null })}
              />
              {dateField("Issue date", "issue_date")}
              {dateField("Sale date", "sale_date")}
              {dateField("Payment due", "due_date")}
              <Field
                label="Place of issue"
                value={form.place ?? inv?.place ?? ""}
                set={form.place !== null}
                reset={() => patch({ place: null })}
                onChange={(v) => patch({ place: v || null })}
              />
              {!isCorrection && (
                <Field
                  label="Currency"
                  mono
                  value={cur}
                  set={form.currency !== null}
                  reset={() => patch({ currency: null })}
                  onChange={(v) => patch({ currency: v.toUpperCase() || null })}
                />
              )}
            </div>
            {isCorrection && (
              <p className="text-sm text-muted-foreground">
                Currency {cur}
                {inv?.exchange_rate &&
                  `, NBP rate ${inv.exchange_rate.rate} (${inv.exchange_rate.table})`}
                : as on the original.
              </p>
            )}
            {cur !== "PLN" && !isCorrection && (
              <div className="space-y-3 border-t pt-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">
                    NBP rate{" "}
                    <span className="font-normal text-muted-foreground">
                      PLN per {cur}
                    </span>
                  </span>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={getRate}
                    disabled={rateBusy}
                  >
                    {rateBusy && <Loader2 className="animate-spin" />}
                    Get NBP rate
                  </Button>
                </div>
                <div className="grid gap-3 sm:grid-cols-[1fr_1.4fr_1.2fr]">
                  <Field
                    label="Rate"
                    mono
                    placeholder="4,3128"
                    value={form.exchange_rate?.rate ?? ""}
                    onChange={(v) => setRate({ rate: v })}
                  />
                  <Field
                    label="Table"
                    mono
                    placeholder="147/A/NBP/2026"
                    value={form.exchange_rate?.table ?? ""}
                    onChange={(v) => setRate({ table: v })}
                  />
                  <Field
                    label="Date"
                    type="date"
                    value={form.exchange_rate?.date ?? ""}
                    onChange={(v) => setRate({ date: v })}
                  />
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>
              {isCorrection ? "Lines after the correction" : "Lines"}
            </CardTitle>
            {preview?.last && !isCorrection && (
              <Button
                className="ml-auto"
                variant="outline"
                size="sm"
                onClick={() =>
                  patch({
                    lines: preview.last!.lines.map((l) => toRow(l, lang)),
                  })
                }
              >
                Copy lines from {preview.last.number}
              </Button>
            )}
          </CardHeader>
          <CardContent className="space-y-2">
            <div
              className={cn(
                lineGrid,
                "hidden text-xs font-medium tracking-wider text-muted-foreground uppercase sm:grid"
              )}
            >
              <span>Name</span>
              <span>Qty</span>
              <span>Unit</span>
              <span>Net price</span>
              <span>VAT</span>
              <span className="text-right">Net</span>
              <span />
            </div>
            {form.lines.map((line, i) => (
              <div key={i} className={lineGrid}>
                <Input
                  className="col-span-3 sm:col-span-1"
                  aria-label="Name"
                  placeholder="Usługi IT"
                  value={line.name}
                  onChange={(e) => setLine(i, { name: e.target.value })}
                />
                <Input
                  className="font-mono"
                  aria-label="Quantity"
                  placeholder="168"
                  value={line.quantity}
                  onChange={(e) => setLine(i, { quantity: e.target.value })}
                />
                <Input
                  aria-label="Unit"
                  placeholder="godz."
                  value={line.unit}
                  onChange={(e) => setLine(i, { unit: e.target.value })}
                />
                <Input
                  className="font-mono"
                  aria-label="Net price"
                  placeholder="100,00"
                  value={line.net_price}
                  onChange={(e) => setLine(i, { net_price: e.target.value })}
                />
                <SimpleSelect
                  className="w-full px-2"
                  value={line.vat}
                  onChange={(v) => setLine(i, { vat: v })}
                  options={vatOptions}
                />
                <span className="text-right font-mono text-sm text-muted-foreground">
                  {preview?.rows[i] ?? ""}
                </span>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label="Remove line"
                  onClick={() =>
                    patch({ lines: form.lines.filter((_, j) => j !== i) })
                  }
                >
                  <X />
                </Button>
              </div>
            ))}
            <Button
              variant="outline"
              size="sm"
              onClick={() => patch({ lines: [...form.lines, blankLine()] })}
            >
              <Plus />
              Add line
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="space-y-2">
            <div className="grid grid-cols-3 gap-4">
              <Total
                label={isCorrection ? "Net difference" : "Net"}
                value={preview?.totals.net}
              />
              <Total
                label={isCorrection ? "VAT difference" : "VAT"}
                value={preview?.totals.vat}
              />
              <Total
                label={preview?.totals.refund ? "To refund" : "To pay"}
                value={preview && `${preview.totals.due} ${cur}`}
                strong
              />
            </div>
            {preview && (hasLines || isCorrection) && (
              <p className="text-sm text-muted-foreground">
                {preview.totals.in_words}
                {preview.totals.vat_pln !== null &&
                  ` · VAT in PLN at the NBP rate: ${preview.totals.vat_pln} PLN`}
              </p>
            )}
          </CardContent>
        </Card>

        <div className="space-y-2">
          {draft.error && <Notice text={draft.error.message} />}
          {clash && (
            <Notice
              text={`Invoice ${clash} already exists: change the number.`}
            />
          )}
          {preview && hasLines && preview.errors.length > 0 && (
            <Notice text={preview.errors} />
          )}
          {preview && preview.warnings.length > 0 && (
            <Notice kind="warn" text={preview.warnings} />
          )}
        </div>

        <div className="flex gap-2">
          <Button disabled={!canSave} onClick={save}>
            {saving && <Loader2 className="animate-spin" />}
            Save and write PDF
          </Button>
          <Button
            variant="ghost"
            render={<a href={`#${back}`} />}
            nativeButton={false}
          >
            Cancel
          </Button>
        </div>
      </div>

      <aside className="lg:sticky lg:top-16 lg:self-start">
        <div className="mb-2 flex items-center gap-2">
          <Eyebrow>Preview · {preview?.pdf_name ?? ""}</Eyebrow>
          {pdf.isFetching && (
            <Loader2 className="size-3 animate-spin text-muted-foreground" />
          )}
        </div>
        <PdfFrame blob={pdf.data} />
      </aside>
    </div>
  )
}

const Total = ({
  label,
  value,
  strong,
}: {
  label: string
  value: string | undefined
  strong?: boolean
}) => (
  <div>
    <Eyebrow>{label}</Eyebrow>
    <div
      className={cn(
        "mt-1 font-mono text-xl",
        strong && "font-bold text-primary"
      )}
    >
      {value ?? "–"}
    </div>
  </div>
)

/** The rendered draft. The object URL changes with every new PDF; the previous one is released then. */
const PdfFrame = ({ blob }: { blob: Blob | undefined }) => {
  const url = useObjectUrl(blob)
  return url ? (
    <iframe
      title="PDF preview"
      src={`${url}#view=FitH&toolbar=0`}
      className="h-[calc(100vh-9rem)] min-h-[32rem] w-full rounded-lg border bg-muted"
    />
  ) : (
    <Skeleton className="h-[calc(100vh-9rem)] min-h-[32rem]" />
  )
}
