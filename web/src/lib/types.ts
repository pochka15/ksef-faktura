// Every type the server sends is generated from the pydantic models (`make gen`).
import type { components } from "./schema"

type S = components["schemas"]

export type State = S["State"]
export type Summary = S["Summary"]
export type FetchedView = S["FetchedView"]
export type InvoiceReply = S["InvoiceReply"]
export type DraftReply = S["DraftReply"]
export type CompareReply = S["CompareReply"]
export type PlanReply = S["PlanReply"]
export type LineView = S["LineView"]
export type Line = S["Line"]
export type Invoice = S["Invoice"]
export type FormLine = Required<S["FormLineInput"]>
export type FormRate = Required<S["FormRateInput"]>
export type Form = Omit<S["FormInput"], "lines"> & { lines: FormLine[] }
export type EnvName = State["envs"][number]
