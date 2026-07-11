const STYLES: Record<string, string> = {
  allow:  "bg-green-100 text-green-800 dark:bg-green-900/40 dark:text-green-300",
  deny:   "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-300",
  redact: "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300",
};

export default function DecisionBadge({ decision }: { decision: string }) {
  const cls = STYLES[decision] ?? "bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-300";
  return (
    <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${cls}`}>
      {decision}
    </span>
  );
}
