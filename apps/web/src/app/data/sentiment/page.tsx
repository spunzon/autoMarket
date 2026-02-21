import { TrendsChart } from "@/components/data/TrendsChart";
import { PolymarketExplorer } from "@/components/data/PolymarketExplorer";

export default function DataSentimentPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Sentiment</h1>
      <TrendsChart />
      <PolymarketExplorer />
    </div>
  );
}
