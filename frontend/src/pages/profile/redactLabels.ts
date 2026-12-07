/** Plain words for the redaction counts ("1 postal code", "2 emails"), shared by the upload result and the preview. */
const LABELS: Record<string, [string, string]> = {
  email: ["email", "emails"],
  url: ["link", "links"],
  phone: ["phone", "phones"],
  address: ["address", "addresses"],
  postal_code: ["postal code", "postal codes"],
  name: ["name", "names"],
  dob: ["birth date", "birth dates"],
  id_number: ["ID number", "ID numbers"],
  handle: ["handle", "handles"],
};

export function countLabel(key: string, n: number): string {
  const [one, many] = LABELS[key] ?? [key.replace(/_/g, " "), key.replace(/_/g, " ")];
  return `${n} ${n === 1 ? one : many}`;
}
