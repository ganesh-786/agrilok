"use client";

import { useEffect } from "react";

import { syncSyllabus } from "@/lib/client/sync";

/**
 * Keeps this exam's progress in step with the student's account, if they
 * turned keeping on. Renders nothing; does nothing for anyone else.
 */
export function ProgressSync({ levelSlug, syllabusId }: { levelSlug: string; syllabusId: string }) {
  useEffect(() => syncSyllabus(levelSlug, syllabusId), [levelSlug, syllabusId]);
  return null;
}
