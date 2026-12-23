import { describe, expect, it } from "vitest";
import { formatMinor } from "@/utils/money";

describe("formatMinor", () => {
  it("formats INR paise to rupees", () => {
    expect(formatMinor(200_000, "INR")).toBe("₹2,000.00");
  });
  it("uses Indian grouping for lakhs", () => {
    expect(formatMinor(50_000_000, "INR")).toBe("₹5,00,000.00");
  });
  it("never invents a value for missing data", () => {
    expect(formatMinor(undefined, "INR")).toBe("Unavailable");
    expect(formatMinor(100, null)).toBe("Unavailable");
  });
  it("rejects non-integer minor units", () => {
    expect(formatMinor(10.5, "INR")).toBe("Invalid amount");
  });
});
