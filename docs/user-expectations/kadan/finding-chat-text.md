# Finding chat text

**Search this chat** in the **Chat options** menu searches the current agent's saved chat text, including older messages behind **Show earlier messages**. Matching ignores letter case and treats punctuation literally. Leading and trailing spaces in the search are ignored. Each matching message counts once, even when it contains the text more than once.

Nothing is counted before the user types. The count then shows the selected match, such as "Match 1 of 3", or says "No matches". **Previous match** and **Next match** move through messages in chat order and wrap at either end. Enter goes to the next match; Shift+Enter goes to the previous one. Kadan reveals older messages when needed and outlines the selected message.

Search uses saved message text, including Markdown source. It does not inspect attachment contents, resource titles, drafts, unsent messages, retired tool activity, other chats or previous revisions. New saved messages update the results. A selected match stays selected while it still matches, and automatic scrolling to new replies pauses while a search is active.

Escape or **Close** clears the search and returns focus to the **Chat options** menu. Closing leaves revealed messages available without jumping to the newest message. Changing agents or chats resets search. Searching does not change the draft, an unsent message or the saved chat.
