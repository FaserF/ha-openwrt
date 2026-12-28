/**
 * @faserf/ha-ui chart re-exports and shared responsive styles (v6.2).
 */
import { css } from "lit";

export {
  CHART_PALETTE,
  buildSmoothPath,
  buildSparklinePoints,
  renderAreaTimeChartSvg,
  renderBarComparison,
  renderDonutChartSvg,
  renderMultiSeriesAreaChart,
  renderPairedBarChart,
  renderSparklineSvg,
  renderStackedMonthlyBarChart,
  type AreaTimeChartOptions,
  type BarComparisonItem,
  type BarComparisonOptions,
  type ChartPoint,
  type DonutChartOptions,
  type DonutSegment,
  type MultiSeriesAreaChartOptions,
  type MultiSeriesLine,
  type PairedBarChartOptions,
  type PairedBarItem,
  type SparklineOptions,
  type StackedMonthBar,
} from "@faserf/ui-core";

export const haChartStyles = css`
  .ha-chart-card {
    padding: var(--faserf-space-md, 1rem);
    border-radius: var(--faserf-radius-lg, 18px);
    background: var(--faserf-surface);
    border: 1px solid var(--faserf-border);
    box-shadow: var(--faserf-shadow-1);
  }
  .ha-chart-header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 10px;
  }
  .ha-chart-title {
    margin: 0;
    font-size: var(--faserf-text-base, 1rem);
    font-weight: 700;
    color: var(--faserf-text);
  }
`;
