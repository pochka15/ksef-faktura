import {
  keepPreviousData,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { toast } from "sonner"

import { api } from "@/lib/api"

/** Everything around the editor; refetched on focus so config and token changes made in the terminal show up. */
export const useAppState = () =>
  useQuery({
    queryKey: ["state"],
    queryFn: api.state,
    refetchOnWindowFocus: true,
    placeholderData: keepPreviousData,
  })

/** One stored invoice with its checks and send history; "" asks for none. */
export const useInvoice = (number: string) =>
  useQuery({
    queryKey: ["invoice", number],
    enabled: number !== "",
    queryFn: () => api.invoice(number),
    refetchOnWindowFocus: true,
  })

/** Every write goes through here: run, refetch, toast. Resolves to false when it failed. */
export const useAct = () => {
  const qc = useQueryClient()
  /** `text` "" refetches without a toast, for small edits whose result is visible anyway. */
  return async (fn: () => Promise<unknown>, text: string) => {
    try {
      await fn()
      await qc.invalidateQueries()
      if (text) toast.success(text)
      return true
    } catch (e) {
      toast.error((e as Error).message, { duration: 8000 })
      return false
    }
  }
}
