import createClient from "openapi-fetch"

import type { paths } from "./schema"
import type { Form } from "./types"

// Typed from the OpenAPI schema the Django layer generates (`make gen`).
const client = createClient<paths>()

type Result<T> = { data?: T; error?: unknown }

const unwrap = async <T>(call: Promise<Result<T>>): Promise<T> => {
  const { data, error } = await call
  if (error !== undefined || data === undefined) {
    const message = (error as { error?: string } | undefined)?.error
    throw new Error(
      typeof message === "string" ? message : "request failed (is the API up?)"
    )
  }
  return data
}

type EnvName = "test" | "demo" | "prod"

export const api = {
  state: () => unwrap(client.GET("/api/state")),
  draft: (form: Form) => unwrap(client.POST("/api/draft", { body: { form } })),
  draftPdf: (form: Form) =>
    unwrap<Blob>(
      client.POST("/api/draft/pdf", {
        body: { form },
        parseAs: "blob",
      }) as Promise<Result<Blob>>
    ),
  save: (form: Form) => unwrap(client.POST("/api/save", { body: { form } })),
  invoice: (number: string) =>
    unwrap(client.GET("/api/invoice", { params: { query: { number } } })),
  open: (number: string) =>
    unwrap(client.POST("/api/open", { body: { number } })),
  plan: (number: string, env: EnvName) =>
    unwrap(client.GET("/api/plan", { params: { query: { number, env } } })),
  send: (number: string, env: EnvName, confirm: string) =>
    unwrap(client.POST("/api/send", { body: { number, env, confirm } })),
  nbp: (currency: string, sale_date: string) =>
    unwrap(client.POST("/api/nbp", { body: { currency, sale_date } })),
  fetch: (env: EnvName, days: number) =>
    unwrap(client.POST("/api/fetch", { body: { env, days } })),
  compare: (number: string, env: EnvName, ksef_number: string) =>
    unwrap(
      client.GET("/api/compare", {
        params: { query: { number, env, ksef_number } },
      })
    ),
}

/** The saved invoice's PDF, as the iframe loads it. */
export const invoicePdfUrl = (number: string) =>
  `/api/invoice/pdf?number=${encodeURIComponent(number)}`
