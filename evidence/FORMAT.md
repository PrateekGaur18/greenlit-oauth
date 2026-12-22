# Evidence file format: evidence/<app>.json
{"app": "...", "checked": "YYYY-MM-DD",
 "claims": [{"id": "gmail-01",
   "topic": "need_own_app|prerequisite|step|review_trigger|review_submission|review_wait|rejection|limit|cost|blocker|contact|automation",
   "claim": "one plain sentence, one fact",
   "label": "official|community|unknown",
   "url": "exact page the fact is on",
   "quote": "at most 14 words copied from that page, the words that prove the claim",
   "note": "conflicts, page date, scope of the claim"}],
 "composio_guide": {"url": "...", "says_setup_time": false, "says_review_wait": false, "covers_review": "none|mentions|explains", "gaps": ["..."], "errors_or_outdated": ["..."]},
 "could_not_find": ["..."]}
