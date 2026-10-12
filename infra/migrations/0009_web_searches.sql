-- Government web pages found for a question the library could not answer
-- (ADR-0014).
--
-- This is a cache, not content. A row is what the search provider returned
-- for one set of search words, kept so that a repeated question costs no
-- second search. Nothing here is reviewed, nothing here is ever shown as an
-- answer, and nothing here is ever given to the model.
--
-- `results` holds only pages on gov.np: anything else is dropped before a row
-- is written. An empty list is a real result ("the search found nothing") and
-- is kept for the same time, so an unanswerable question is not searched for
-- again on every ask.
--
-- `query` is the search words that were sent. Like `answers.question`, it is
-- question text with no account or client attached, and a question refused
-- for personal details never reaches this table.
create table web_searches (
    query_hash text primary key check (query_hash ~ '^[0-9a-f]{64}$'),
    query      text not null,
    provider   text not null,
    results    jsonb not null default '[]'::jsonb check (jsonb_typeof(results) = 'array'),
    fetched_at timestamptz not null default now(),
    expires_at timestamptz not null,
    constraint web_searches_expires_after_fetch check (expires_at > fetched_at)
);

-- Old rows are found by age when they are cleared out.
create index web_searches_expires_idx on web_searches (expires_at);
