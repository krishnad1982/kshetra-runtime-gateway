const STYLES: Record<string, string> = {
  low:      "bg-blue-100 text-blue-800 dark:bg-blue-900/40 dark:text-blue-300",
  medium:   "bg-yellow-100 text-yellow-800 dark:bg-yellow-900/40 dark:text-yellow-300",
  high:     "bg-orange-100 text-orange-800 dark:bg-orange-900/40 dark:text-orange-300",
  critical: "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-300",
};

export default function SeverityBadge({ severity }: { severity: string }) {
  const cls = STYLES[severity] ?? "bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-300";
  return (
    <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${cls}`}>
      {severity}
    </span>
  );
}
