import { useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { Loader2 } from "lucide-react"

import { Comparison } from "@/components/shared/comparison"
import { Notice } from "@/components/shared/notice"
import { Segmented } from "@/components/shared/segmented"
import { SimpleSelect } from "@/components/shared/simple-select"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { api } from "@/lib/api"
import { navigate } from "@/lib/route"
import type { CompareReply, EnvName, FetchedView, State } from "@/lib/types"

export const KsefPage = ({ st }: { st: State }) => {
  const qc = useQueryClient()
  // Only prod unless the app runs with --test-envs; then you pick one each time.
  const multi = st.envs.length > 1
  const [env, setEnv] = useState<EnvName | null>(multi ? null : st.envs[0])
  const [days, setDays] = useState("90")
  const [fetching, setFetching] = useState(false)
  const [fetchError, setFetchError] = useState("")
  const [fetchMessage, setFetchMessage] = useState("")

  const [ours, setOurs] = useState(st.invoices[0]?.number ?? "")
  const [reference, setReference] = useState("")
  const [comparison, setComparison] = useState<CompareReply | null>(null)
  const [compareError, setCompareError] = useState("")

  const runFetch = async () => {
    if (!env) return
    setFetching(true)
    setFetchError("")
    setFetchMessage("")
    try {
      const r = await api.fetch(env, Number(days))
      setFetchMessage(
        `${r.count} invoice${r.count === 1 ? "" : "s"} issued in the last ${days} days on KSeF ${env}.`
      )
      await qc.invalidateQueries()
    } catch (e) {
      setFetchError((e as Error).message)
    }
    setFetching(false)
  }

  const runCompare = async (f: FetchedView) => {
    setReference(f.ksef_number)
    setCompareError("")
    setComparison(null)
    try {
      setComparison(await api.compare(ours, f.env as EnvName, f.ksef_number))
    } catch (e) {
      setCompareError((e as Error).message)
    }
  }

  const slug = st.invoices.find((i) => i.number === ours)?.slug

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Fetch</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            {multi && (
              <Segmented
                label="Environment"
                value={env}
                onChange={setEnv}
                options={st.envs.map((e): [EnvName, string] => [e, e])}
              />
            )}
            <label className="flex items-center gap-2 text-sm">
              last
              <Input
                type="number"
                min={1}
                max={90}
                className="w-20"
                value={days}
                onChange={(e) => setDays(e.target.value)}
              />
              days
            </label>
            <Button
              onClick={runFetch}
              disabled={!env || fetching || !st.tokens[env]}
            >
              {fetching && <Loader2 className="animate-spin" />}
              {env ? `Fetch from ${multi ? env : "KSeF"}` : "Fetch"}
            </Button>
          </div>
          {env && !st.tokens[env] && (
            <Notice
              kind="warn"
              text={`No ${env} token yet: add it in the terminal (it needs the view-invoices permission).`}
            />
          )}
          {fetchError && <Notice text={fetchError} />}
          {fetchMessage && <Notice kind="ok" text={fetchMessage} />}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Downloaded</CardTitle>
          {st.invoices.length > 0 && (
            <SimpleSelect
              className="ml-auto w-64"
              value={ours}
              onChange={setOurs}
              options={st.invoices.map((i): [string, string] => [
                i.number,
                `${i.number} · ${i.buyer.slice(0, 30)}`,
              ])}
            />
          )}
        </CardHeader>
        <CardContent>
          {st.fetched.length === 0 ? (
            <p className="text-sm text-muted-foreground">Nothing yet.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Number</TableHead>
                  <TableHead>Issued</TableHead>
                  <TableHead>Buyer</TableHead>
                  <TableHead className="text-right">Gross</TableHead>
                  <TableHead>KSeF number</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {st.fetched.map((f) => (
                  <TableRow
                    key={`${f.env}/${f.ksef_number}`}
                    data-state={reference === f.ksef_number ? "selected" : ""}
                  >
                    <TableCell className="font-mono font-semibold">
                      {f.number}
                    </TableCell>
                    <TableCell className="font-mono text-muted-foreground">
                      {f.issue_date}
                    </TableCell>
                    <TableCell className="max-w-56 truncate">
                      {f.buyer}
                    </TableCell>
                    <TableCell className="text-right font-mono">
                      {f.gross}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      <Badge
                        className="mr-1.5"
                        variant={f.env === "prod" ? "default" : "secondary"}
                      >
                        {f.env}
                      </Badge>
                      {f.ksef_number}
                    </TableCell>
                    <TableCell>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={!ours}
                        onClick={() => runCompare(f)}
                      >
                        Compare
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {(compareError || comparison) && (
        <Card>
          <CardHeader>
            <CardTitle>
              {ours} vs {reference}
            </CardTitle>
            {slug && (
              <Button
                className="ml-auto"
                variant="outline"
                size="sm"
                onClick={() => navigate(`/invoice/${slug}`)}
              >
                Open {ours}
              </Button>
            )}
          </CardHeader>
          <CardContent>
            {compareError && <Notice text={compareError} />}
            {comparison && <Comparison c={comparison} />}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
