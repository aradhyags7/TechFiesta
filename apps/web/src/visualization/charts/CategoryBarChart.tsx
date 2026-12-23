/**
 * Supplied values per category (Apache ECharts), one axis and one unit. Several
 * series share the axis only when they share the unit; a missing value is a gap
 * with "Unavailable" in the table, never a zero bar. With two or more series the
 * legend and the table say which bar is which, so colour is not the only channel.
 */
import { useEffect, useRef, useState } from "react";
import { BarChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { init, use as useModules, type ECharts } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useTokens } from "@/stores/theme";

useModules([BarChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

export interface CategorySeries {
  name: string;
  color: string;
  /** One per category; null when not supplied. */
  values: (number | null)[];
}

interface Props {
  categories: string[];
  series: CategorySeries[];
  /** Names the chart and its table for screen readers. */
  label: string;
  unit: string;
}

const show = (v: number | null | undefined) => (v === null || v === undefined ? "Unavailable" : v.toLocaleString("en-IN"));

export function CategoryBarChart({ categories, series, label, unit }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<ECharts | null>(null);
  const [tableOpen, setTableOpen] = useState(false);
  const many = series.length > 1;
  const { color } = useTokens();

  useEffect(() => {
    const c = init(host.current!);
    chart.current = c;
    const resize = new ResizeObserver(() => c.resize());
    resize.observe(host.current!);
    return () => {
      resize.disconnect();
      c.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const axisText = { color: color.fgMuted, fontSize: 11 };
    chart.current?.setOption(
      {
        animation: false,
        grid: { left: 56, right: 16, top: many ? 32 : 16, bottom: 28 },
        legend: many ? { top: 4, right: 8, itemWidth: 10, itemHeight: 10, textStyle: { color: color.fg, fontSize: 11 } } : { show: false },
        xAxis: { type: "category", data: categories, axisLabel: axisText, axisLine: { lineStyle: { color: color.border } }, axisTick: { show: false } },
        yAxis: { type: "value", axisLabel: axisText, splitLine: { lineStyle: { color: color.border } } },
        tooltip: {
          trigger: "axis",
          axisPointer: { type: "shadow" },
          backgroundColor: color.surface,
          borderColor: color.border,
          textStyle: { color: color.fg, fontSize: 12 },
          valueFormatter: (v: unknown) => `${show(v as number | null)} ${v === null || v === undefined ? "" : unit}`.trim(),
        },
        series: series.map((s) => ({
          type: "bar",
          name: s.name,
          data: s.values,
          barMaxWidth: 18,
          barGap: "12%",
          itemStyle: { color: s.color, borderRadius: [4, 4, 0, 0], borderColor: color.surface, borderWidth: 1 },
        })),
      },
      { notMerge: true },
    );
  }, [categories, series, unit, many, color]);

  const summary = categories.map((cat, i) => `${cat}: ${series.map((s) => `${many ? `${s.name} ` : ""}${show(s.values[i])}`).join(", ")}`).join("; ");
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={host} className="min-h-0 flex-1" role="img" aria-label={`${label}, ${unit}. ${summary || "No data."}`} />
      <details className="border-t border-border text-xs" onToggle={(e) => setTableOpen(e.currentTarget.open)}>
        <summary className="cursor-pointer px-3 py-1.5 text-fg-muted hover:text-fg">Show as table</summary>
        {tableOpen && (
          <div className="max-h-40 overflow-auto px-3 pb-2">
            <table className="w-full font-mono" aria-label={label}>
              <thead className="text-left text-fg-muted">
                <tr>
                  <th className="font-bold">Run</th>
                  {series.map((s) => <th key={s.name} className="text-right font-bold">{s.name} ({unit})</th>)}
                </tr>
              </thead>
              <tbody>
                {categories.map((cat, i) => (
                  <tr key={cat}>
                    <td>{cat}</td>
                    {series.map((s) => <td key={s.name} className="text-right">{show(s.values[i])}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
    </div>
  );
}
