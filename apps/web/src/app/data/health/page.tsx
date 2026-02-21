import { HealthTable } from "@/components/data/HealthTable";
import { GapTable } from "@/components/data/GapTable";
import { QualityPanel } from "@/components/data/QualityPanel";

export default function DataHealthPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Health &amp; Quality</h1>
      <HealthTable />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GapTable />
        <QualityPanel />
      </div>
    </div>
  );
}
