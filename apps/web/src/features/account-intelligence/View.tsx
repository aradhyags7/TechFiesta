import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function AccountIntelligenceView() {
  return <ModulePlaceholder spec={{
    title: "Account Intelligence", milestone: "M3", priority: "P0",
    purpose: "Detailed account view: supplied risk score + model version, predicted role/confidence, supporting observed transactions and counterparties.",
    renderer: "ECharts (trends) + tables",
    contracts: ["ml/risk-score", "intelligence/account-role", "domain/transaction"],
    gaps: ["Counterparty details payload", "Per-account transaction query endpoint"],
  }} />;
}
