-- The quota governor counts a third kind of request: a search of government
-- web pages (ADR-0014).
--
-- It has its own daily ceiling for the same reason generation and embedding
-- have theirs (ADR-0004): the provider's free allowance is finite, and the
-- system should pause visibly at a ceiling of its own before the provider
-- refuses or starts charging.
alter table quota_usage drop constraint quota_usage_kind_check;
alter table quota_usage add constraint quota_usage_kind_check
    check (kind in ('generate', 'embed', 'web_search'));
