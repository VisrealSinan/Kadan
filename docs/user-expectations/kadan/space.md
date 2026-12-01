# Space

**Space** is Kadan's library for the things you and your agent make and save, modeled on ChatGPT's Space. It holds pages, slide decks, images and other files, organized into folders. Kadan provides the library; Tsuchi stores the items. Chats, memories and personas are not Space items.

## What appears in Space

- **Pages** are editable Markdown documents. A page can contain subpages, which show beneath it.
- **Slides** are slide decks the agent or Tsuchi created.
- **Images** and **Files** are anything uploaded to chat or uploaded to Space.
- **Folders** group any of these, and can hold other folders.

Replies saved with **Save to Space** in chat become pages, and pages the agent writes during a chat appear here too.

## Browsing

**Your items** shows the top level of Space; opening a folder shows what it holds, with a path back to the top. **Show** narrows the list to **Pages**, **Slides**, **Images** or **Files** from every folder, and search matches item names in every folder. While a filter or search is on, the heading says so ("All pages", "Search results") and each item shows which folder it is in. **Pinned** collects pinned items, and **Recently updated** lists recently changed items. **Layout** shows items as a **List** or a **Grid**; the choice is remembered in this browser.

Space updates by itself: it checks for changes every few seconds while it is open and whenever you come back to the window, so pages the agent saves appear without reopening Space. If a check fails, the last list stays on screen and the next check tries again. A failed first load is reported with **Try again** and is never shown as an empty Space.

## Creating and changing items

**New** offers **New page**, **New folder**, or **Upload files** into the folder being viewed. Uploads are limited to 100 MB per file. Each item's **…** menu can **Open**, **Rename**, **Pin** or **Unpin**, **Move to…** another folder or back to Your items, **Download** files and images, or **Move to Trash**. A folder cannot be moved into itself or into a folder inside it.

Opening a page shows it formatted; **Edit** changes its title and text. The editor has buttons for **Bold**, **Heading**, **List** and **Link**, and pages are still saved as plain text with formatting marks. Leaving with unsaved changes asks first. Saving reports a problem rather than replacing changes made elsewhere since the page was opened; the unsaved text stays in the editor so it can be copied before reopening. Slides open in a viewer that counts "Slide 3 of 10", with previous and next controls. Images open in a preview; other files show their details in plain words (such as "PDF document") with **Download**.

## Trash

**Move to Trash** acts at once and shows "Moved to Trash." with **Undo**, which brings the item back where it was, including everything inside a folder. A folder moves to Trash with everything inside it. Items in **Trash** have a **Restore** button. A page inside a folder or page that is in Trash can only be restored after the folder or page holding it; a file whose folder is still in Trash is restored to Your items. A file attached to a chat or page cannot be moved to Trash while it is in use; when its folder is trashed, the file moves to Your items instead. Trash is not emptied automatically, and Kadan offers no permanent delete.

## Limits

Space belongs to one agent and has no sharing. Kadan does not continuously sync items, edit slides, preview arbitrary file contents, or read text inside uploaded PDFs or recordings. Opening an item does not add it to the agent's next reply; the agent uses its tools to find and read Space items when mentioned. Agents can [find stored files and share their links](file-delivery.md).

See [Space design](../../architecture/kadan/space.md).
