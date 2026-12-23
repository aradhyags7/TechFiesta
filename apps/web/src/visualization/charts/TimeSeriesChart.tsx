/**
 * One count over time (Apache ECharts). The chart is created once per mount and
 * theme, and only its data changes afterwards. One series, so no legend: the panel title names it.
 */
import { useEffect, useRef, useState } from "react";
import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { init, use as useModules, type ECharts } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useTokens } from "@/stores/theme";
import { formatUtc } from "@/utils/time";
import type { Point } from "./series";

useModules([BarChart, LineChart, GridComponent, TooltipComponent, CanvasRenderer]);

interface Props {
  data: Point[];
  kind: "bar" | "line";
  /** Names the chart for screen readers, e.g. "Transactions per minute". */
  label: string;
  /** Unit after a value, e.g. "transactions". */
  unit: string;
}

const timeOf = (ms: number) => formatUtc(new Date(ms).toISOString());

export function TimeSeriesChart({ data, kind, label, unit }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<ECharts | null>(null);
  const [tableOpen, setTableOpen] = useState(false);
  const { color } = useTokens();

  useEffect(() => {
    const axisText = { color: color.fgMuted, fontSize: 11 };
    const c = init(host.current!);
    chart.current = c;
    c.setOption({
      animation: false,
      useUTC: true,
      grid: { left: 40, right: 16, top: 16, bottom: 28 },
      xAxis: {
        type: "time",
        axisLabel: { ...axisText, hideOverlap: true },
        axisLine: { lineStyle: { color: color.border } },
        axisTick: { show: false },
        splitLine: { show: false },
      },
      yAxis: { type: "value", minInterval: 1, axisLabel: axisText, splitLine: { lineStyle: { color: color.border } } },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: color.fgMuted } },
        backgroundColor: color.surface,
        borderColor: color.border,
        textStyle: { color: color.fg, fontSize: 12 },
        formatter: (p: unknown) => {
          const [ms, count] = (p as { value: Point }[])[0]!.value;
          return `${timeOf(ms)}<br/>${count} ${unit}`;
        },
      },
      series: [
        kind === "bar"
          ? { type: "bar", data: [], itemStyle: { color: color.accent, borderRadius: [4, 4, 0, 0] }, barMaxWidth: 12 }
          : { type: "line", data: [], showSymbol: false, lineStyle: { color: color.accent, width: 2 }, itemStyle: { color: color.accent } },
      ],
    });
    const resize = new ResizeObserver(() => c.resize());
    resize.observe(host.current!);
    return () => {
      resize.disconnect();
      c.dispose();
      chart.current = null;
    };
  }, [kind, unit, color]);

  useEffect(() => {
    chart.current?.setOption({ series: [{ data }] });
  }, [data, kind, unit, color]);

  const latest = data.at(-1);
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div
        ref={host}
        className="min-h-0 flex-1"
        role="img"
        aria-label={`${label}. ${latest ? `Latest: ${latest[1]} ${unit} at ${timeOf(latest[0])}.` : "No data."}`}
      />
      <details className="border-t border-border text-xs" onToggle={(e) => setTableOpen(e.currentTarget.open)}>
        <summary className="cursor-pointer px-3 py-1.5 text-fg-muted hover:text-fg">Show as table</summary>
        {tableOpen && (
          <div className="max-h-40 overflow-auto px-3 pb-2">
            <table className="w-full font-mono" aria-label={label}>
              <thead className="text-left text-fg-muted">
                <tr><th className="font-bold">Time</th><th className="text-right font-bold">{unit}</th></tr>
              </thead>
              <tbody>
                {data.filter((d) => d[1] > 0).map((d) => (
                  <tr key={d[0]}><td>{timeOf(d[0])}</td><td className="text-right">{d[1]}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
    </div>
  );
}
