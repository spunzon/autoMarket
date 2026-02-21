import { MacroChart } from "@/components/data/MacroChart";

export default function DataMacroPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Macro Assets</h1>
      <p className="text-sm text-muted-foreground">
        Normalized % returns vs BTC — S&P 500, Gold, US Dollar Index
      </p>
      <MacroChart />
    </div>
  );
}
