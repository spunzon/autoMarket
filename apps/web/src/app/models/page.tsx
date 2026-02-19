import { PredictionCard } from "@/components/models/PredictionCard";
import { ModelPerformance } from "@/components/models/ModelPerformance";
import { CalibrationPlot } from "@/components/models/CalibrationPlot";

export default function ModelsPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Models & Predictions</h1>

      {/* Top row */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <PredictionCard />
        <div className="lg:col-span-2">
          <ModelPerformance />
        </div>
      </div>

      {/* Calibration */}
      <CalibrationPlot />
    </div>
  );
}
