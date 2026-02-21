import { FundingChart } from "@/components/data/FundingChart";
import { OIChart } from "@/components/data/OIChart";

export default function DataDerivativesPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Derivatives</h1>
      <FundingChart />
      <OIChart />
    </div>
  );
}
