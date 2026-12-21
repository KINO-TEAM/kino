import type { OrderSummary } from "../../shared/api/types";
import { CHANNEL_LABEL } from "../../shared/charts";
import { formatTime, PAYMENT_LABEL } from "../../shared/format";
export const defaults = { text: "", method: "", channel: "", status: "" };
export function range(day: string, period: string, end: string): [string, string] | null {
  if (!day || !/^\d{4}-\d\d-\d\d$/.test(day) || day.startsWith("0000")) return null;
  if (period === "custom") return end >= day && end.length === 10 ? [day, end] : null;
  const date = new Date(day + "T00:00:00Z");
  const iso = () => date.toISOString().slice(0, 10);
  if (period === "week") date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7));
  if (period === "month") date.setUTCDate(1);
  const start = iso();
  if (period === "week") date.setUTCDate(date.getUTCDate() + 6);
  if (period === "month") date.setUTCMonth(date.getUTCMonth() + 1, 0);
  return date.getUTCFullYear() > 9999 || date.getUTCFullYear() < 1 ? null : [start, iso()];
}

const titles = ["번호", "접수", "채널", "고객 · 전달", "메뉴 · 옵션", "금액 · 수금", "상태"];
export const columns = titles.map((label, id) => ({
  label,
  id,
  width: [4, 5, 6, 9, 13, 8, 6][id]!,
  visible: true,
}));
export const key = "kino.ledger.columns.v1";
export function readColumns(raw?: string) {
  try {
    const parsed = JSON.parse(raw ?? localStorage.getItem(key) ?? "null");
    if (
      !Array.isArray(parsed) ||
      parsed.length !== columns.length ||
      new Set(parsed.map((c) => c.id)).size !== columns.length
    )
      return columns;
    return parsed.map(({ id, width, visible }) => {
      if (
        !Number.isInteger(id) ||
        !columns[id] ||
        typeof visible !== "boolean" ||
        (!visible && (id === 0 || id === 6)) ||
        !Number.isInteger(width) ||
        width < Math.min(5, columns[id]!.width) ||
        width > 36
      )
        throw Error();
      return { ...columns[id]!, width: width as number, visible: visible as boolean };
    });
  } catch {
    return columns;
  }
}

function cell(value: string) {
  const clean = Array.from(value)
    .filter((c) => {
      const n = c.codePointAt(0)!;
      return n >= 32 && (n < 55296 || n > 57343) && n !== 65534 && n !== 65535;
    })
    .join("");
  const safe = (/^\s*[=+@-]/.test(clean) ? "'" : "") + clean;
  return (
    '<Cell><Data ss:Type="String">' +
    safe.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;") +
    "</Data></Cell>"
  );
}
export function xml(
  items: OrderSummary[],
  cancellation?: import("../../shared/practice").Cancellation,
) {
  const rows = [
    [
      "영업일",
      "번호",
      "접수",
      "플랫폼",
      "고객",
      "전화 끝자리",
      "메뉴",
      "금액(원)",
      "결제방식",
      "수금",
      "상태",
      "요청·메모",
    ],
    ...items.map((o) => [
      o.business_date,
      String(o.order_no),
      formatTime(o.ordered_at),
      CHANNEL_LABEL[o.channel],
      o.contact_masked?.customer_name ?? "",
      o.contact_masked?.phone_last4 ?? "",
      o.item_lines.map((i) => i.name + " ×" + i.quantity).join(", "),
      String(o.total.amount),
      o.payment_method ? PAYMENT_LABEL[o.payment_method] : "",
      cancellation?.has(o.id) ? "합계 제외" : o.payment_status === "paid" ? "수금" : "미수",
      cancellation?.has(o.id) ? "취소" : o.status === "accepted" ? "접수" : o.status,
      o.has_note ? "있음" : "",
    ]),
  ];
  const ns = "urn:schemas-microsoft-com:office:spreadsheet";
  return (
    '<?xml version="1.0" encoding="UTF-8"?><?mso-application progid="Excel.Sheet"?><Workbook xmlns="' +
    ns +
    '" xmlns:ss="' +
    ns +
    '"><Worksheet ss:Name="Mock 장부"><Table>' +
    rows.map((row) => "<Row>" + row.map(cell).join("") + "</Row>").join("") +
    "</Table></Worksheet></Workbook>"
  );
}
export function download(
  items: OrderSummary[],
  cancellation?: import("../../shared/practice").Cancellation,
) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([xml(items, cancellation)], { type: "application/xml;charset=utf-8" }),
  );
  a.download = "kino-mock.xml";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
