# Saving replies to Space

Each saved agent reply with text has a **Reply options** menu. **Save to Space** saves the reply in one click. Tsuchi saves an editable Markdown page in the agent's [Space](space.md), with the stored reply's text, source links and attachment references. The page title comes from the reply's first line, or "Saved reply" when that line is empty. Files are linked rather than copied. Saving requires Kadan and Tsuchi, without Hikari, a downloaded AI model or another agent reply.

While saving, the reply shows "Saving…" until storage confirms. Then it shows "Saved to Space" with **Open**, which opens the saved page in Space, and **Undo**, which moves the new page to Space's Trash. Saving the same reply again after **Undo** brings that page back.

One page is saved per reply. Saving again returns that page with any later edits intact, including its original or edited title. A reply saved earlier shows "Already saved to Space" with **Open** and no **Undo**, so a page that may have been edited is never moved to Trash by mistake. The page and chat are independent: later changes to either do not update the other. General page editing, revisions and restoration remain in Tsuchi.

A failure says "Can't save this reply to Space." with **Try again**. Trying again checks or creates the same page, so a lost answer from storage does not create a second copy or overwrite edits.

The source chat and reply must still exist in the same agent's active chat records, including when trying again. When the reply's page is in Trash for another reason, saving says "This reply's page is in Space's Trash." with **Open Space**; restore the page from Space's Trash before saving that reply again. Kadan does not silently recreate it. Trashing or changing the source does not remove an already saved page.

Saving does not schedule work, keep every reply automatically, add the page to future reply context or guarantee recall. See [Tsuchi Spaces](../tsuchi/spaces.md) and [revisions](../tsuchi/revisions.md).
