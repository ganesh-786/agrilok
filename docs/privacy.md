# Privacy

Written to be read, not to be survived. If anything here is buried, vague or
technically-true-but-misleading, that is a bug - please report it.

> Status: the product does not exist yet, so nothing described here is currently
> collected from anyone. This is the commitment the product will be built to.

## The short version

- We do not put your personal information into the AI model. Ever.
- We collect as little as possible.
- We do not sell anything, and there are no advertising trackers.
- Core study content is free and is never paywalled.

## The AI model and your data

Study answers are generated using Google's Gemini API on its **free tier**.

**This matters and we are not going to bury it:** content sent to the free tier
may be used by Google to improve its products, and may be seen by human
reviewers. That is Google's published policy for that tier, not a rumour.

So the rule is absolute:

> **No personally identifiable information is ever placed in a prompt.**

What goes to the model is the public syllabus text we retrieved plus your study
question. What never goes is your name, email, phone number, location, or
anything that identifies you.

If you type personal details into a question, they would be sent as part of that
question - so please do not. We will design the interface to discourage it, but
we cannot filter what we cannot recognise.

## Searching the web

**A new question is also sent to a web search service.** While the library is
being searched, the question is sent to Tavily, which looks for pages on the
web, with Nepal's government sites (`gov.np`) preferred. If the library
answers, what Tavily found is thrown away. If it does not, the pages are shown
beside the refusal, as pages to read and never as an answer. No AI model is
shown them.

What you should know about that:

- Tavily receives the words of your question and nothing else: no name, no
  account, no address of the page you are on.
- Tavily's terms, as we read them on 2026-10-08, let it keep what it is sent
  and use it to improve its services and train models. That is the same
  exposure as the free Gemini tier above, and the same rule follows from it.
- **A question that looks as if it contains a phone number or an email is
  never sent**, to Tavily or to the model. We cannot recognise a name, so
  please do not write one.
- A question that has been asked before is not sent again: the pages found
  are kept for seven days with the words searched for, and with nothing that
  says who asked.
- **Some questions are never sent to the search at all**: one that asks for
  explicit, violent or illegal material, for a way to harm oneself, or for a
  way to cheat in the exam. The library is still searched, and the reply
  says the web was not and why. We count how many questions were stopped
  and of which kind. We do not keep which question it was beyond what is
  already kept for every question (see the table below).

**When no page can be shown**, because none was found or the day's allowance
is used up, we offer a link that opens a search limited to `gov.np` at Google,
in a new tab. Nothing happens until you press it. When you do, Google receives
your question, as it would if you had typed it there yourself. We tell Google
nothing about the page you came from, and we receive nothing back: we do not
see whether you pressed the link or what you found. The link is not offered
for a question we refused for personal details either, or for one the search
was stopped for.

## The conversation in the Ask panel

The questions you ask and what came back are kept in your browser, in this
tab only, so they are still there when you move between pages or reload.
They are kept for one exam at a time, at most twenty of them, and they are
gone when you close the tab or press *Clear conversation*. They stay on your
device: the copy in the tab is never sent anywhere. A question you have
typed and not yet sent is kept the same way.

## What we collect

| Data | Why | Notes |
|---|---|---|
| Anonymous account identifier (if you turn on "Keep my progress") | To keep a copy of your progress | A random id. The account has no name, phone number or email. Held in two cookies the page's scripts cannot read |
| Study progress - answers, mistakes due for review, topics opened, saved questions, finished mock tests | Spaced repetition and mock test history | Kept in your browser. A copy is kept with the anonymous account only if you turn that on. Never sent to the model |
| Error reports | To fix crashes | Scrubbed of identifying data |
| Aggregate usage counts | To know whether we can stay within the free tier | Not tied to individuals |
| Questions asked, with the answer given or the web pages found | So a repeated question is not sent to the model or the web search twice | Kept without any account, client or address. Do not write anything about yourself in a question |

We do not collect: your exam results, your identity documents, your payment
details (there are no payments for core content), or your contacts.

## What we do not do

- No advertising trackers.
- No selling or sharing of personal data.
- No dark patterns to push a paid tier. Core content is free.
- No claiming an answer is verified when no human has checked it.

## Your data, your call

- Use the app without an account. Every feature works without one; "Keep my
  progress" is off until you turn it on.
- "Delete the kept copy" on the Practice page deletes everything the account
  saved and signs the browser out at once. Your progress in the browser stays.
  The account's random id and the time of deletion are kept, so that nothing
  can be saved to it again.
- Ask for your data, or for your account and its data to be deleted, at
  ganeshchaudhary4400@gmail.com. Deletion means deletion.
- Reading study content does not require an account.

### When that search cannot run

If no search key is set, the day's searches are used up, or the search
service fails, a question the library could not answer is sent to Wikipedia's
own search instead
([ADR-0016](adr/0016-ask-wikipedia-when-the-web-search-cannot-run.md)).

- It is sent only after the library has refused. A question the library
  answers never goes to Wikipedia.
- Wikipedia receives the words that say what the question is about, with
  words such as "what" and "is" removed, and nothing else: no name, no
  account, no address of the page you are on. A question in Devanagari goes
  to the Nepali Wikipedia, any other to the English one.
- The same two rules hold: a question that looks as if it contains a phone
  number or an email is never sent, and neither is a question the search is
  stopped for.
- Each request tells Wikipedia which program is asking and how to reach the
  maintainer, as Wikipedia asks every program to. That is the project's
  public contact address, not anything about you.
- Wikipedia's servers are run by the Wikimedia Foundation. What it keeps
  about a request is set by its own privacy policy, which we have not
  summarised here.
- Only a page your question names is shown, and what was found is kept for
  seven days with the words searched for and nothing that says who asked.

## Processors

| Who | What they handle |
|---|---|
| Google (Gemini API) | Your study question and retrieved public source text - **no personal data** |
| Tavily (web search) | The words of a new study question - **no personal data**, never a question that looks as if it contains a phone number or an email, and never one the search is stopped for |
| Wikimedia Foundation (Wikipedia's search) | The subject words of a study question the library could not answer, and only when the web search above cannot run - **no personal data**, under the same two rules as Tavily |
| Supabase | The anonymous account, and the copy of your progress, only if you turn on "Keep my progress" |
| Sentry | Error reports, scrubbed |
| Hosting providers | Standard request logs |

Google Search is not on this list because we send it nothing. It receives a
question only when you choose to open the search yourself.

## Children

Not directed at children. Loksewa aspirants are adults.

## Changes

Material changes will be recorded in [CHANGELOG.md](../CHANGELOG.md) rather than
quietly swapped in. Contact: ganeshchaudhary4400@gmail.com.

## For contributors

This is not only a user-facing promise - it is a build rule:

- Never add personal data to a prompt, a log line, a test fixture, or an error
  report.
- Never log a full question body together with an account identifier.
- Treat any change that widens data collection as needing explicit discussion in
  its own issue, not a line in a larger PR.
- Refused questions are already stored so they are not sent to the model twice.
  `agrilok-ingest gaps` reads those rows back for the maintainer and records
  nothing new. It prints question text to a terminal and must never be served
  by the API.
