# Saving replies to Space

Every saved agent reply containing text has a **Reply options** menu with **Save to Space**. One click saves the reply as an editable Markdown page in your agent's [Space](space.md) (**Tsuchi** stores the page along with its source links and attachment references).

The page title comes from the reply's first line—or "Saved reply" if that line is empty. Attached files are linked rather than duplicated. Saving only needs Kadan and Tsuchi; it works without Hikari, a downloaded AI model, or another agent reply.

## What happens when you save

- **First save:** The reply shows "Saving…" until storage confirms, then shows "Saved to Space" with **Open** (opens the new page in Space) and **Undo** (moves the new page to Space's Trash). Saving that same reply again after **Undo** restores the page.
- **Already saved:** Each reply maps to a single Space page. Saving again opens that existing page with all your later edits and title changes intact. Previously saved replies display "Already saved to Space" with **Open** and no **Undo**, so an edited page is never trashed by mistake. Once saved, the page and chat are independent—editing one never changes the other.
- **Save failure:** Displays "Can't save this reply to Space." with **Try again**. Retrying checks for or creates that same page, so a lost response from storage never creates a duplicate or overwrites edits.
- **Page in Trash:** If the reply's page was moved to Trash for another reason, saving displays "This reply's page is in Space's Trash." with **Open Space** so you can restore it first—Kadan never silently creates a duplicate.

The original chat and reply must still be active in the same agent's chat records (including when retrying). Trashing or editing the source chat never deletes an already saved page.

Saving a reply does not schedule work, save future replies automatically, add the page into future chat context, or guarantee recall. See [Tsuchi Spaces](../tsuchi/spaces.md) and [revisions](../tsuchi/revisions.md).
