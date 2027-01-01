/** Statuses as people read them. */
export const DECISION: Record<string, string> = {
  undecided: "Undecided",
  shortlisted: "Shortlisted",
  on_hold: "On hold",
  rejected: "Rejected",
};

export function years(months: number, approximate: boolean) {
  const whole = Math.floor(months / 12);
  const rest = months % 12;
  const parts = [
    whole && `${whole} ${whole === 1 ? "year" : "years"}`,
    rest && `${rest} ${rest === 1 ? "month" : "months"}`,
  ].filter(Boolean);
  return (approximate ? "about " : "") + (parts.join(" ") || "0 months");
}

/** Does the requirement ask for a length of time? Then the counted total is worth showing. */
export const asksForYears = (text: string) => /\b(years?|months?)\b/i.test(text);
