import type { ExamContext } from "@/lib/contracts";
import type { CommonQuestion } from "@/lib/types";

/**
 * The questions answered ahead of time that belong to this exam.
 *
 * The API returns a whole level, so Level 4 and Level 7 never mix here. An
 * answer scoped to another province is about that province's exam, so only
 * this province's and those scoped to no province (the Constitution) are kept.
 */
export function readyForContext(questions: CommonQuestion[], ctx: ExamContext): CommonQuestion[] {
  return questions.filter((q) => q.province === null || q.province === ctx.province);
}
