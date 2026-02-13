import { BtcPriceCard } from "@/components/dashboard/BtcPriceCard";
import { PriceChart } from "@/components/dashboard/PriceChart";
import { SystemStatus } from "@/components/dashboard/SystemStatus";

export default function Dashboard() {
  return (
    <div className="space-y-6">
      {/* Top row */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <BtcPriceCard />
        <div className="lg:col-span-2">
          <SystemStatus />
        </div>
      </div>

      {/* Chart */}
      <PriceChart />
    </div>
  );
}
