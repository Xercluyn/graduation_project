/** "2026/12/14 09:05" in local time. */
export function formatDateTime(date) {
  const p = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}/${p(date.getMonth() + 1)}/${p(date.getDate())} ${p(date.getHours())}:${p(date.getMinutes())}`;
}
