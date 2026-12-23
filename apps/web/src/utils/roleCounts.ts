/**
 * Display-only counts of supplied role records, per role, for one ring and
 * snapshot. Never a judgement: they count records, and say so where shown.
 */
import { ACCOUNT_ROLES, type AccountRole, type AccountRoleKind } from "@/api/generated/contracts";

export type RoleKey = AccountRoleKind | "none";

export interface RoleCounts {
  byRole: Record<AccountRoleKind, number>;
  /** Ring members with no role record. null when the ring has no record at this snapshot. */
  withoutRole: number | null;
}

/** null when the snapshot has no role records at all: that is "Unavailable", never a row of zeros. */
export function roleCounts(roles: AccountRole[], ringAccounts: string[] | undefined): RoleCounts | null {
  if (roles.length === 0) return null;
  const byRole = Object.fromEntries(ACCOUNT_ROLES.map((r) => [r, 0])) as Record<AccountRoleKind, number>;
  for (const r of roles) byRole[r.role]++;
  const withRole = new Set(roles.map((r) => r.account_id));
  return { byRole, withoutRole: ringAccounts ? ringAccounts.filter((a) => !withRole.has(a)).length : null };
}

/** The accounts a role selection names, among those with a record or in the ring. */
export function accountsWithRole(role: RoleKey, roles: AccountRole[], ringAccounts: string[] | undefined): string[] {
  if (role !== "none") return roles.filter((r) => r.role === role).map((r) => r.account_id).sort();
  const withRole = new Set(roles.map((r) => r.account_id));
  return (ringAccounts ?? []).filter((a) => !withRole.has(a)).sort();
}
