---
name: wiki-save
description: "Keep something from the current chat in the user's wiki: a decision, a fact the user told you, a result or an answer that took work. Not for documents and web pages; use wiki-add for those. Triggers: save this, remember this in my wiki, note this down, keep this answer."
---

# Keep something from the chat

1. **Decide what will matter in a month.** Keep the result and its reasons, not the conversation.
   If it isn't clear what the user wants to keep, ask one short question.
2. **Find its place.** Call `open_wiki` once for the rules, and `search_wiki` for the topic. Extend
   the page that already covers it. Make a new page only if there is none.
3. **Prepare one change** for `preview_change`. Prefer `edits` for an existing page: they only
   replace the text that you name.
   - Write it so that it makes sense without this chat. Use dates instead of "today".
   - Say where it comes from: the user said it, a page says it, or you concluded it. Never present
     your own knowledge as something the user said.
   - Link related pages in both directions.
4. **Show the user** in one or two lines what will be kept and where, then call `apply_change`. If
   they asked you to save it, that is their yes. Ask first if you would replace or delete something
   that the wiki says.

Never save passwords, keys or codes. Suggest a password manager.

If a tool says that a page changed, read it again and make a new preview.
