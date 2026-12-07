import { describe, expect, it } from "vitest";

import { readyForContext } from "@/lib/ready-answers";
import type { ExamContext } from "@/lib/contracts";
import type { CommonQuestion } from "@/lib/types";

function question(id: string, province: string | null): CommonQuestion {
  return {
    id,
    question: id,
    province,
    served_count: 0,
    review: {
      state: "ai_assisted_pending_review",
      reviewed_by: null,
      reviewed_at: null,
      self_review: null,
    },
  };
}

describe("ready answers for an exam", () => {
  const lumbini = {
    level: "level_7",
    province: "lumbini",
    group: "agri_economics_marketing",
  } as ExamContext;

  it("keeps this province and the ones for every province, never another province", () => {
    const all = [
      question("lumbini-stages", "lumbini"),
      question("sudurpaschim-stages", "sudurpaschim"),
      question("constitution", null),
    ];
    expect(readyForContext(all, lumbini).map((q) => q.id)).toEqual([
      "lumbini-stages",
      "constitution",
    ]);
  });
});
