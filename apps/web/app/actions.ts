"use server";

import { randomUUID } from "node:crypto";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { ApiUnavailableError, api } from "@/lib/api";
import type { AskResult, ExamProfile } from "@/lib/contracts";
import {
  contextPath,
  groupFromSlug,
  isProvince,
  parseContext,
  placeOf,
  sameContext,
  switchPath,
} from "@/lib/context";
import { SIMULATION_COOKIE, ask, getSimulation, syllabusFor } from "@/lib/data";
import { validateQuestion } from "@/lib/data/demo/ask";
import { demoAnswersAllowed } from "@/lib/demo-answers";
import { nepalToday } from "@/lib/dates";
import { isLang } from "@/lib/i18n";
import type { AskResponse } from "@/lib/types";
import { LANG_COOKIE } from "@/lib/preferences";
import {
  PROFILE_COOKIE,
  adoptedProfile,
  checkExamDate,
  parseProfile,
  serializeProfile,
} from "@/lib/profile";

const YEAR = 60 * 60 * 24 * 365;

const cookieOptions = {
  maxAge: YEAR,
  sameSite: "lax" as const,
  path: "/",
  httpOnly: true,
  secure: process.env.NODE_ENV === "production",
};

function safeReturnPath(value: FormDataEntryValue | null): string {
  // Only ever redirect within this site.
  const path = typeof value === "string" ? value : "/";
  return path.startsWith("/") && !path.startsWith("//") ? path : "/";
}

export async function setLanguage(formData: FormData): Promise<void> {
  const lang = formData.get("lang");
  if (typeof lang === "string" && isLang(lang)) {
    (await cookies()).set(LANG_COOKIE, lang, cookieOptions);
  }
  redirect(safeReturnPath(formData.get("returnTo")));
}

// --- Exam profile ------------------------------------------------------------------------

export type ProfileState = {
  errors: Partial<Record<"level" | "province" | "group" | "examDate", string>>;
  values: { level: string; province: string; group: string; examDate: string };
};

export async function saveProfile(
  _previous: ProfileState,
  formData: FormData,
): Promise<ProfileState> {
  const values = {
    level: String(formData.get("level") ?? ""),
    province: String(formData.get("province") ?? ""),
    group: String(formData.get("group") ?? ""),
    examDate: String(formData.get("examDate") ?? ""),
  };
  const errors: ProfileState["errors"] = {};
  const slug = values.level === "level_4" ? "level-4" : values.level === "level_7" ? "level-7" : "";
  if (!slug) errors.level = "level";
  if (!isProvince(values.province)) errors.province = "province";
  if (!groupFromSlug(values.group)) errors.group = "group";
  const dateError = checkExamDate(values.examDate, nepalToday());
  if (dateError) errors.examDate = dateError;
  const ctx = parseContext({ level: slug, province: values.province, group: values.group });
  if (!ctx || Object.keys(errors).length) return { errors, values };

  const profile: ExamProfile = { ...ctx, examDate: values.examDate || null };
  const store = await cookies();
  const previous = parseProfile(store.get(PROFILE_COOKIE)?.value);
  store.set(PROFILE_COOKIE, serializeProfile(profile), cookieOptions);
  const switched =
    previous &&
    (previous.level !== profile.level ||
      previous.province !== profile.province ||
      previous.group !== profile.group);
  redirect(`${contextPath(ctx)}${switched ? "?switched=1" : ""}`);
}

/**
 * Change level, commission or service group from the exam bar on any study
 * page. The student stays in the same section of the new exam.
 *
 * Looking at another exam and making it the saved one are different things:
 * the profile cookie changes only when the form's "save" box is ticked. Ticking
 * it without changing a choice is how an exam opened from a shared link is
 * adopted: the student stays on the page and the exam becomes theirs. Every
 * combination of valid values is an exam, whether or not its syllabus is in
 * the library; the page that opens says what is missing rather than quietly
 * opening a different exam.
 */
export async function switchExam(formData: FormData): Promise<void> {
  const ctx = parseContext({
    level: String(formData.get("level") ?? ""),
    province: String(formData.get("province") ?? ""),
    group: String(formData.get("group") ?? ""),
  });
  if (!ctx) redirect("/start");
  const from = safeReturnPath(formData.get("from"));
  if (formData.get("save") === "on") {
    const store = await cookies();
    const previous = parseProfile(store.get(PROFILE_COOKIE)?.value);
    store.set(PROFILE_COOKIE, serializeProfile(adoptedProfile(previous, ctx)), cookieOptions);
  }
  // Nothing to switch to: stay exactly where the student was.
  if (sameContext(placeOf(from)?.ctx ?? null, ctx)) redirect(from);
  redirect(switchPath(from, ctx));
}

// --- Ask ---------------------------------------------------------------------------------------

/**
 * Why a question was not answered at all: something to fix in the question,
 * or nothing that could answer it. Shown beside the question box, with the
 * question left in it.
 */
export type AskProblem =
  | "too_short"
  | "too_long"
  | "personal_data"
  | "unreadable"
  | "rate_limited"
  | "no_service"
  | "try_later";

/** One reply in the conversation, and where it came from. */
export type AskTurn =
  // The real service: an answer with its citations, or a refusal with what
  // the web search found beside it (ADR-0014, ADR-0015).
  | { via: "api"; result: AskResponse }
  // The service could not be reached, so the prototype's own notes answered.
  // The web is never searched in this mode: only the service can judge
  // whether a question may be searched for at all.
  | { via: "demo"; result: Exclude<AskResult, { status: "invalid" }> };

export type AskState =
  | { status: "idle" }
  | { status: "done"; id: string; turn: AskTurn }
  | { status: "problem"; id: string; question: string; problem: AskProblem };

/**
 * Answer a written question.
 *
 * The real service is asked first, from this server, so the browser never
 * calls it and its address never leaves here. If it cannot be reached, a
 * deployed site says to try again, with the question left in the box. In
 * development the prototype's demo notes answer instead and the reply says
 * so (lib/demo-answers.ts). The level,
 * commission and service group come from the page the question was asked on
 * and are checked again here, so one exam's question is never answered from
 * another's.
 */
export async function askAction(_previous: AskState, formData: FormData): Promise<AskState> {
  const question = String(formData.get("question") ?? "");
  const id = randomUUID();
  const problem = (kind: AskProblem): AskState => ({
    status: "problem",
    id,
    question,
    problem: kind,
  });

  const ctx = parseContext({
    level: String(formData.get("level") ?? ""),
    province: String(formData.get("province") ?? ""),
    group: String(formData.get("group") ?? ""),
  });
  if (!ctx) return problem("no_service");
  // Checked here first, so a question with a phone number or an email in it
  // is stopped on this server and sent nowhere at all.
  const invalid = validateQuestion(question);
  if (invalid?.status === "invalid") return problem(invalid.reason);

  // A facilitator's "new answers paused" switch is a prototype state, shown
  // from the prototype's own engine (docs/usability-testing.md).
  const demo = demoAnswersAllowed(process.env.AGRILOK_DEMO_ANSWERS, process.env.NODE_ENV);
  const simulated = demo && (await getSimulation()).aiUnavailable;
  if (!simulated) {
    try {
      const reply = await api.ask(ctx.level, {
        question: question.trim(),
        province: ctx.province,
        service_group: ctx.group,
      });
      if ("error" in reply) {
        return problem(reply.error === "rate_limited" ? "rate_limited" : "unreadable");
      }
      return { status: "done", id, turn: { via: "api", result: reply } };
    } catch (error) {
      if (!(error instanceof ApiUnavailableError)) throw error;
      // The question is not logged, here or anywhere on this server.
      // The reason ("ECONNREFUSED", "answered 403") is what tells a missing
      // address from a crashed API or a token that does not match.
      console.warn(`ask: the answer service could not be reached: ${error.message}`);
      if (!demo) return problem("try_later");
    }
  }

  const syllabus = syllabusFor(ctx);
  if (!syllabus) return problem("no_service");
  try {
    const result = await ask(syllabus, question, null);
    if (result.status === "invalid") return problem(result.reason);
    return { status: "done", id, turn: { via: "demo", result } };
  } catch {
    return problem("no_service");
  }
}

// --- Prototype tools (docs/usability-testing.md) ------------------------------------------

export async function setSimulation(formData: FormData): Promise<void> {
  const flags = [
    formData.get("ai") === "on" ? "ai" : "",
    formData.get("sources") === "on" ? "sources" : "",
  ]
    .filter(Boolean)
    .join(",");
  const store = await cookies();
  if (flags) store.set(SIMULATION_COOKIE, flags, { ...cookieOptions, maxAge: 60 * 60 * 24 });
  else store.delete(SIMULATION_COOKIE);
  redirect("/prototype?applied=1");
}
