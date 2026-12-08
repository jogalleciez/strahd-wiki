# Summary instructions

Summaries go on wiki pages for a Curse of Strahd campaign. They must be true to the player's log and nothing else.

## Entity summaries

Input: `data/work/entities/<id>.md`, which holds every log paragraph that mentions the entity, grouped by session.
Output: `data/summaries/<id>.md`, plain markdown, no frontmatter, no heading.

- 2 to 4 sentences saying who or what this is and what role it plays in the campaign so far.
- Every sentence links the session it comes from, using the link given in the context file, for example `([Session 46](/sessions/2025-10-02))`.
- Use only facts in the context paragraphs. If they say little, write less. Never add knowledge of the published adventure.
- Neutral third person, past tense for events. Use the canonical name.

## Session recaps

Input: `data/log/sessions/<slug>.md`.
Output: `data/summaries/sessions/<slug>.md`, plain markdown, no heading.

- 2 to 4 sentences on what happened in the session, in order.
- Only what the log says. No links needed; the recap sits on the session's own page.
