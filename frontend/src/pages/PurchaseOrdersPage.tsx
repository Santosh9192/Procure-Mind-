import { useDeferredValue, useEffect, useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { purchaseOrderApi, vendorApi } from "../lib/endpoints";
import { formatDate, formatMoney, getErrorMessage, titleCase } from "../lib/utils";
import { canManage } from "../lib/permissions";
import { useAuthStore } from "../store/auth";
import { toast } from "../store/ui";
import { Icon } from "../components/icons";
import {
  Button,
  Drawer,
  EmptyState,
  ErrorState,
  Field,
  IconButton,
  Input,
  Modal,
  PageHeader,
  Pagination,
  SearchInput,
  Select,
  Skeleton,
  StatusBadge,
  TableSkeleton,
  KeyValue,
} from "../components/ui";

const LIMIT = 20;

const itemSchema = z.object({
  description: z.string().min(2, "Describe the item.").max(500),
  quantity: z.number().positive("Quantity must be more than zero."),
  unit_price: z.number().min(0, "Unit price cannot be negative."),
  unit_of_measure: z.string().min(1).max(20),
});

const poSchema = z.object({
  po_number: z.string().min(1, "Enter a PO number.").max(64),
  vendor_id: z.string().min(1, "Choose a vendor."),
  issue_date: z.string().min(1, "Choose an issue date."),
  expected_delivery_date: z.string().optional(),
  currency: z.string().trim().length(3, "Use a 3-letter currency code."),
  tax_amount: z.number().min(0, "Tax cannot be negative."),
  notes: z.string().max(2000).optional(),
  items: z.array(itemSchema).min(1, "Add at least one line item.").max(200),
});

type POValues = z.infer<typeof poSchema>;

function CreatePurchaseOrderModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const vendorsQuery = useQuery({
    queryKey: ["vendors", "po-options"],
    queryFn: () => vendorApi.list({ limit: 100, offset: 0, status: "active" }),
    enabled: open,
  });
  const form = useForm<POValues>({
    resolver: zodResolver(poSchema),
    defaultValues: {
      po_number: "",
      vendor_id: "",
      issue_date: new Date().toISOString().slice(0, 10),
      expected_delivery_date: "",
      currency: "USD",
      tax_amount: 0,
      notes: "",
      items: [{ description: "", quantity: 1, unit_price: 0, unit_of_measure: "unit" }],
    },
  });
  const { fields, append, remove } = useFieldArray({ control: form.control, name: "items" });
  const items = form.watch("items");
  const tax = form.watch("tax_amount") || 0;
  const subtotal = items.reduce((sum, item) => sum + Number(item.quantity || 0) * Number(item.unit_price || 0), 0);

  const mutation = useMutation({
    mutationFn: (values: POValues) =>
      purchaseOrderApi.create({
        po_number: values.po_number,
        vendor_id: values.vendor_id,
        issue_date: values.issue_date,
        expected_delivery_date: values.expected_delivery_date || null,
        currency: values.currency.toUpperCase(),
        tax_amount: values.tax_amount,
        notes: values.notes || null,
        items: values.items.map((item) => ({
          description: item.description,
          quantity: item.quantity,
          unit_price: item.unit_price,
          unit_of_measure: item.unit_of_measure,
        })),
      }),
    onSuccess: (po) => {
      queryClient.invalidateQueries({ queryKey: ["purchase-orders"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast("Purchase order created", "success", `${po.po_number} is ready for invoice matching.`);
      form.reset();
      onClose();
    },
    onError: (error) => toast("Could not create purchase order", "error", getErrorMessage(error)),
  });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Create a purchase order"
      description="Invoices are matched to this PO by number, vendor, lines and amounts."
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button icon="plus" loading={mutation.isPending} onClick={form.handleSubmit((values) => mutation.mutate(values))}>
            Create purchase order
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="PO number" error={form.formState.errors.po_number?.message} required>
          <Input placeholder="PO-2026-1001" {...form.register("po_number")} />
        </Field>
        <Field label="Vendor" error={form.formState.errors.vendor_id?.message} required>
          <Select {...form.register("vendor_id")}>
            <option value="">Choose a vendor</option>
            {vendorsQuery.data?.items.map((vendor) => (
              <option key={vendor.id} value={vendor.id}>
                {vendor.name} ({vendor.code})
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Issue date" error={form.formState.errors.issue_date?.message} required>
          <Input type="date" {...form.register("issue_date")} />
        </Field>
        <Field label="Expected delivery" error={form.formState.errors.expected_delivery_date?.message}>
          <Input type="date" {...form.register("expected_delivery_date")} />
        </Field>
        <Field label="Currency" error={form.formState.errors.currency?.message} required>
          <Input maxLength={3} placeholder="USD" {...form.register("currency")} />
        </Field>
        <Field label="Tax amount" error={form.formState.errors.tax_amount?.message}>
          <Input type="number" min="0" step="0.01" {...form.register("tax_amount", { valueAsNumber: true })} />
        </Field>
      </div>

      <div className="mt-5">
        <div className="mb-2 flex items-center justify-between">
          <p className="text-xs font-semibold text-slate-700">Line items</p>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            icon="plus"
            onClick={() => append({ description: "", quantity: 1, unit_price: 0, unit_of_measure: "unit" })}
          >
            Add line
          </Button>
        </div>
        <div className="space-y-2.5">
          {fields.map((field, index) => (
            <div key={field.id} className="grid gap-2 rounded-lg border border-slate-200 bg-slate-50/50 p-3 sm:grid-cols-[1fr_90px_100px_90px_36px]">
              <Input placeholder="Description" aria-label={`Description line ${index + 1}`} {...form.register(`items.${index}.description`)} />
              <Input type="number" min="0" step="0.001" placeholder="Qty" aria-label={`Quantity line ${index + 1}`} {...form.register(`items.${index}.quantity`, { valueAsNumber: true })} />
              <Input type="number" min="0" step="0.01" placeholder="Unit price" aria-label={`Unit price line ${index + 1}`} {...form.register(`items.${index}.unit_price`, { valueAsNumber: true })} />
              <Input placeholder="Unit" aria-label={`Unit line ${index + 1}`} {...form.register(`items.${index}.unit_of_measure`)} />
              <IconButton
                icon="trash"
                label={`Remove line ${index + 1}`}
                className="self-center text-rose-500 hover:bg-rose-50"
                onClick={() => fields.length > 1 && remove(index)}
              />
              {form.formState.errors.items?.[index]?.description ? (
                <p className="text-[10px] text-rose-600 sm:col-span-5">
                  {form.formState.errors.items[index]?.description?.message}
                </p>
              ) : null}
            </div>
          ))}
        </div>
        {typeof form.formState.errors.items?.message === "string" ? (
          <p className="mt-2 text-xs text-rose-600">{form.formState.errors.items.message}</p>
        ) : null}
      </div>

      <div className="mt-4 rounded-lg bg-slate-50 px-4 py-3 text-xs">
        <div className="flex justify-between text-slate-500">
          <span>Subtotal</span>
          <span className="font-semibold text-slate-700">{formatMoney(subtotal, "USD")}</span>
        </div>
        <div className="mt-1 flex justify-between text-slate-500">
          <span>Tax</span>
          <span className="font-semibold text-slate-700">{formatMoney(tax, "USD")}</span>
        </div>
        <div className="mt-1.5 flex justify-between border-t border-slate-200 pt-1.5 font-bold text-navy-900">
          <span>Total</span>
          <span>{formatMoney(subtotal + tax, "USD")}</span>
        </div>
      </div>
    </Modal>
  );
}

function PurchaseOrderDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["purchase-order", id],
    queryFn: () => purchaseOrderApi.get(id as string),
    enabled: Boolean(id),
  });

  return (
    <Drawer open={Boolean(id)} onClose={onClose} title={data?.po_number ? `Purchase order ${data.po_number}` : "Purchase order"} description="Line items, totals and delivery details.">
      {isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-24" />
          <Skeleton className="h-40" />
        </div>
      ) : isError || !data ? (
        <ErrorState message={getErrorMessage(error)} />
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge value={data.status} />
            <span className="text-xs text-slate-500">
              {data.vendor.name} · {data.vendor.code}
            </span>
          </div>
          <dl className="grid grid-cols-2 gap-4 rounded-lg bg-slate-50 p-4">
            <KeyValue label="Issue date">{formatDate(data.issue_date)}</KeyValue>
            <KeyValue label="Expected delivery">{formatDate(data.expected_delivery_date)}</KeyValue>
            <KeyValue label="Subtotal">{formatMoney(data.subtotal, data.currency)}</KeyValue>
            <KeyValue label="Tax">{formatMoney(data.tax_amount, data.currency)}</KeyValue>
            <KeyValue label="Total">
              <span className="font-bold text-navy-900">{formatMoney(data.total_amount, data.currency)}</span>
            </KeyValue>
            <KeyValue label="Created">{formatDate(data.created_at)}</KeyValue>
          </dl>
          {data.notes ? (
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Notes</p>
              <p className="mt-1 text-xs leading-relaxed text-slate-600">{data.notes}</p>
            </div>
          ) : null}
          <div>
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Line items ({data.items.length})</p>
            <div className="overflow-hidden rounded-lg border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="table-head">
                  <tr>
                    <th className="px-3 py-2">#</th>
                    <th className="px-3 py-2">Description</th>
                    <th className="px-3 py-2 text-right">Qty</th>
                    <th className="px-3 py-2 text-right">Price</th>
                    <th className="px-3 py-2 text-right">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.id} className="border-t border-slate-100">
                      <td className="px-3 py-2 text-slate-400">{item.line_number}</td>
                      <td className="px-3 py-2 text-slate-700">{item.description}</td>
                      <td className="px-3 py-2 text-right text-slate-600">{item.quantity}</td>
                      <td className="px-3 py-2 text-right text-slate-600">{formatMoney(item.unit_price, data.currency)}</td>
                      <td className="px-3 py-2 text-right font-semibold text-navy-900">{formatMoney(item.line_total, data.currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </Drawer>
  );
}

export function PurchaseOrdersPage() {
  const user = useAuthStore((state) => state.user);
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search.trim());
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => setOffset(0), [deferredSearch, status]);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["purchase-orders", { deferredSearch, status, offset }],
    queryFn: () =>
      purchaseOrderApi.list({
        search: deferredSearch || undefined,
        status: status || undefined,
        limit: LIMIT,
        offset,
      }),
  });

  return (
    <>
      <PageHeader
        eyebrow="Procure to pay"
        title="Purchase orders"
        description="Authorized commitments used for invoice matching."
        actions={
          canManage(user?.role) ? (
            <Button icon="plus" onClick={() => setCreateOpen(true)}>
              Create purchase order
            </Button>
          ) : null
        }
      />

      <div className="card mb-4 flex flex-wrap items-center gap-2 p-3">
        <SearchInput value={search} onChange={setSearch} placeholder="Search PO number or vendor…" className="w-full sm:w-80" />
        <Select value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Filter by PO status" className="w-full sm:w-48">
          <option value="">All statuses</option>
          {["draft", "issued", "partially_received", "received", "cancelled"].map((value) => (
            <option key={value} value={value}>
              {titleCase(value)}
            </option>
          ))}
        </Select>
      </div>

      <div className="card overflow-hidden">
        {isLoading ? (
          <TableSkeleton rows={7} columns={6} />
        ) : isError ? (
          <ErrorState message={getErrorMessage(error)} onRetry={() => refetch()} compact />
        ) : (data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon="cart"
            title={deferredSearch || status ? "No purchase orders match these filters" : "No purchase orders yet"}
            description={
              deferredSearch || status
                ? "Clear the filters and try again."
                : "Create a PO so invoices can be matched against an authorized commitment."
            }
            action={
              canManage(user?.role) && !deferredSearch && !status ? (
                <Button icon="plus" onClick={() => setCreateOpen(true)}>
                  Create the first purchase order
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[840px] text-left">
                <thead className="table-head">
                  <tr>
                    <th className="px-5 py-3">PO number</th>
                    <th className="px-5 py-3">Vendor</th>
                    <th className="px-5 py-3">Issue date</th>
                    <th className="px-5 py-3">Delivery</th>
                    <th className="px-5 py-3 text-right">Total</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {data?.items.map((po) => (
                    <tr key={po.id} className="border-b border-slate-100 last:border-0 hover:bg-slate-50/70">
                      <td className="whitespace-nowrap px-5 py-3.5">
                        <button type="button" onClick={() => setSelected(po.id)} className="text-xs font-semibold text-navy-900 hover:text-brand-700">
                          {po.po_number}
                        </button>
                      </td>
                      <td className="max-w-[240px] px-5 py-3.5">
                        <p className="truncate text-xs text-slate-700">{po.vendor.name}</p>
                        <p className="text-[10px] text-slate-400">{po.vendor.code}</p>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">{formatDate(po.issue_date)}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">{formatDate(po.expected_delivery_date)}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-right text-xs font-bold text-navy-900">{formatMoney(po.total_amount, po.currency)}</td>
                      <td className="whitespace-nowrap px-5 py-3.5"><StatusBadge value={po.status} /></td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-right">
                        <button
                          type="button"
                          onClick={() => setSelected(po.id)}
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold text-brand-600 hover:bg-brand-50"
                        >
                          View <Icon name="chevronRight" size={12} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination total={data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </div>

      <CreatePurchaseOrderModal open={createOpen} onClose={() => setCreateOpen(false)} />
      <PurchaseOrderDrawer id={selected} onClose={() => setSelected(null)} />
    </>
  );
}
