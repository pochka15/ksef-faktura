import { useState } from "react"

import { Notice } from "@/components/shared/notice"
import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { CompareReply } from "@/lib/types"

const Paths = ({ paths, sign }: { paths: string[]; sign: "+" | "−" }) => (
  <ul className="space-y-0.5 font-mono text-xs">
    {paths.map((p) => (
      <li key={p}>
        <span className={sign === "+" ? "text-primary" : "text-warning"}>
          {sign}
        </span>{" "}
        {p}
      </li>
    ))}
  </ul>
)

const Heading = ({ children }: { children: string }) => (
  <h3 className="mt-4 mb-2 text-sm font-semibold">{children}</h3>
)

/** What differs between our XML and one downloaded from KSeF. */
export const Comparison = ({ c }: { c: CompareReply }) => {
  const [showVarying, setShowVarying] = useState(false)
  return (
    <div className="mt-4">
      {c.consistent && (
        <Notice
          kind="ok"
          text={`Same structure and fixed values as ${c.reference}.`}
        />
      )}
      {c.missing.length > 0 && (
        <>
          <Heading>Only in the KSeF invoice</Heading>
          <Paths paths={c.missing} sign="−" />
        </>
      )}
      {c.extra.length > 0 && (
        <>
          <Heading>Only in ours</Heading>
          <Paths paths={c.extra} sign="+" />
        </>
      )}
      {c.different.length > 0 && (
        <>
          <Heading>
            Different values on fields that usually stay the same
          </Heading>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Field</TableHead>
                <TableHead>Ours</TableHead>
                <TableHead>KSeF</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {c.different.map((d) => (
                <TableRow key={d.path}>
                  <TableCell className="font-mono text-xs">{d.path}</TableCell>
                  <TableCell className="whitespace-normal">{d.ours}</TableCell>
                  <TableCell className="whitespace-normal">
                    {d.reference}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </>
      )}
      {c.varying.length > 0 && (
        <>
          <Button
            variant="ghost"
            size="sm"
            className="mt-3"
            onClick={() => setShowVarying(!showVarying)}
          >
            {c.varying.length} per-invoice values differ as expected{" "}
            {showVarying ? "▴" : "▾"}
          </Button>
          {showVarying && (
            <Table className="mt-2">
              <TableBody>
                {c.varying.map((d) => (
                  <TableRow key={d.path}>
                    <TableCell className="font-mono text-xs">
                      {d.path}
                    </TableCell>
                    <TableCell className="font-mono text-xs whitespace-normal">
                      {d.ours}
                    </TableCell>
                    <TableCell className="font-mono text-xs whitespace-normal text-muted-foreground">
                      {d.reference}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </>
      )}
    </div>
  )
}
