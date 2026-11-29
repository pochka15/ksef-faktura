import { SentBadges } from "@/components/shared/sent-badges"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { navigate } from "@/lib/route"
import type { State } from "@/lib/types"

export const InvoicesPage = ({ st }: { st: State }) =>
  st.invoices.length === 0 ? (
    <p className="py-10 text-center text-muted-foreground">No invoices yet.</p>
  ) : (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Number</TableHead>
          <TableHead>Issued</TableHead>
          <TableHead>Buyer</TableHead>
          <TableHead className="text-right">Gross</TableHead>
          <TableHead>KSeF</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {st.invoices.map((inv) => (
          <TableRow
            key={inv.slug}
            className="cursor-pointer"
            onClick={() => navigate(`/invoice/${inv.slug}`)}
          >
            <TableCell className="font-mono font-semibold">
              <a href={`#/invoice/${inv.slug}`}>{inv.number}</a>
            </TableCell>
            <TableCell className="font-mono text-muted-foreground">
              {inv.issue_date}
            </TableCell>
            <TableCell className="max-w-80 truncate">{inv.buyer}</TableCell>
            <TableCell className="text-right font-mono whitespace-nowrap">
              {inv.gross_text} {inv.currency}
            </TableCell>
            <TableCell>
              <SentBadges sent={inv.sent} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
