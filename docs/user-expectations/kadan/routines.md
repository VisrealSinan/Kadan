# Routines and automatic check-ins

Routines let your agent handle reminders, timers, and repeating work on a schedule, even when the Kadan window is closed. With the **Automatic check-in**, your agent quietly checks once a minute whether anything needs its attention. **Kadan** runs the schedule, **Tsuchi** saves routines, past runs, and check-ins, and **Hikari** supplies the local AI model.

## What routines can schedule

A routine combines plain-language instructions with one **When** choice:

- **Every day**, **Every weekday**, **Every week** on chosen days, or **Every month** on a chosen day of the month, at a chosen time. Days 29 to 31 run on the last day of shorter months.
- **Every few hours:** repeats after a chosen number of hours or minutes.
- **Once, on a date:** runs once at a chosen local date and time. If you ask your agent in chat for a reminder on a specific day without mentioning a time (for example, *"On Tuesday remind me to move the turkey"*), it defaults to **9:00 AM** local time and confirms that time clearly.
- **Once, after a wait:** runs once after a chosen number of minutes or hours, up to one year.

Only the fields a choice needs appear next to it. A new routine starts as every day at 9:00 AM, so scheduling takes one choice plus the instructions.

**More options** holds the rest:

- **Name:** leave it blank and Kadan names the routine from its instructions.
- **Vary the time a little** (repeating routines): each run lands at a slightly different minute around the chosen time (for example, *"around 9pm"*). It varies by up to 10 minutes unless you choose anywhere from 1 to 180 minutes.
- **Wait until I'm not chatting:** while you are chatting, an image is generating, or another routine or task is running, a one-time routine waits and a repeating routine skips that run.

Routines have **no paused state**. A routine is either active on its schedule or deleted. **Delete** asks first ("It won't run again. This can't be undone."), removes the schedule so it never runs again, and keeps its past runs in **Past runs**. You can make it again anytime if you want it back.

## Making routines

You can set up routines in two ways:

- **In chat:** Ask your agent directly for a timer, reminder, or repeating job, or ask it to list, edit, or delete existing routines. When you ask for ongoing upkeep (such as *"make sure my machine stays up to date"*), the agent turns it into a sensible repeating routine rather than claiming to watch continuously. If you ask your agent to *"constantly be doing some work"* (or similar open-ended ongoing work) without saying how often, it replies in its own voice offering a repeating check-in routine that waits until you're not chatting, and asks how often you would like it to check before making it.
- **From New routine:** With **Routines** shown in the sidebar, choose **New routine** (or choose **New task** and switch the page to **Schedule it**). The page asks "What would you like done?". Enter the **Instructions**, pick **When**, and choose **Save routine**.

## Sidebar, editing, and run records

Choose **Routines** in the **Tasks | Routines** toggle at the top of the sidebar. The search box under the toggle (**Search routines**) filters routines and runs and opens any section with matches. The sidebar shows:

- **Running:** A collapsible section that appears only while one or more routine or check-in runs are waiting to start or running.
- **Today or tomorrow:** Routines whose next run falls today or tomorrow in local time.
- **After tomorrow:** Routines whose next run is later than that.
- **Past runs:** A collapsible section (always shown with its count and starting collapsed) holding finished, failed, and stopped runs from routines and automatic check-ins. Older runs load with **Show more runs**.

Times that vary read "Today around 9:00 AM".

- **Viewing and editing a routine:** Clicking a routine shows when it runs, its next and last run, its instructions, and its past runs. **Edit** changes its name, instructions, schedule, or other options; **Delete** removes it. If the routine changed somewhere else while you were editing, Kadan loads the latest version into the editor and says "This routine changed while you were editing. Check the latest version and save again." If a routine can't be found, the page offers **Back to routines**.
- **Opening a run:** Clicking a run in **Running**, **Past runs**, or a routine's past runs opens its read-only record: its status (**Waiting to start**, **Running**, **Done**, **Failed**, or **Stopped**), when it started and finished, the instructions (or why the agent checked in), the agent's notes under **What happened**, and any **Updates**. The steps it took sit behind a **Show 3 steps** toggle, each as a plain line, with the full record under **Details**. If the run sent something to your main chat, **View in chat** goes straight there; if its routine still exists, **Open routine** goes back to it (otherwise the run says **Routine deleted**). Active runs update live and offer **Stop**. If a run can't be opened, Kadan says "Can't open this routine run" with **Try again** and **Back to routines**.

## Quiet background runs and hand-offs

Kadan keeps a separate record for each routine run, outside your main chat:

- **Quiet by default:** Ordinary notes and work stay inside the run's record and do not clutter your main chat. Your agent only messages you in the main chat when it deliberately sends a reminder, answer, update, or heads-up.
- **Tasks, T3 Code, and image hand-offs:** When a routine starts a [task](work.md), a [T3 Code](plugins.md) task, or an image, it runs on its own without pausing in **Needs input** for approval. If a coding tool asks a clarifying question, your agent answers it on your behalf using your personality settings, memories, and recent chat.
- **Genuine blockers:** If a handed-off task hits something your agent cannot responsibly resolve alone, such as a missing password, a required sign-in, or a personal choice that can't be undone, it stops the task cleanly and sends you a message in the main chat explaining what it needs.

## Missed schedules, priority, stopping, and failures

- **Missed schedules after sleep or downtime:**
  - **One-time routines** always catch up once as soon as Kadan is running again; if a run is two minutes or more late, the agent knows how late it is and can acknowledge the delay naturally.
  - **Repeating routines** never stack multiple missed runs. If Kadan wakes up within a short window (up to two hours, or half the time between runs for short intervals), the routine catches up once and knows it is late; otherwise it skips straight to the next future run.
- **No overlapping runs:** If a repeating routine is still running when its next run is due, Kadan skips that run and moves on to the next one.
- **Chat comes first:** Background routine work gives way to your live chat, so chat stays quick.
- **Stopping a run:** Opening a run in **Running** and choosing **Stop** stops the remaining work without undoing what is already done (such as messages already sent or changes already made).
- **Failures:** When a routine or check-in run cannot finish, Kadan marks it **Failed** in **Past runs**, shows a red dot on the **Routines** toggle until you open the failed run, and posts a brief plain-language heads-up in your main chat. Opening the failed run says "This run didn't finish." with what went wrong under **Details**, and clears its dot; you can also ask your agent in chat what happened.

## Automatic check-in

With the **Automatic check-in**, your agent checks once a minute whether anything needs its attention. Hikari runs the check with the local AI model on the computer running Kadan. It needs no setup, switch, or outside account.

- **Pet feedback:** While your agent is idle and checking in, your agent's [pet](pets.md) briefly shows a subtle thinking animation. Active chat, typing, or drafting always takes priority over it.
- **Quiet when nothing is needed:** If the check-in decides nothing needs attention right now, it stays completely silent: no chat message is sent and nothing is added to **Past runs**.
- **Conservative and respectful:** The check-in only wakes your agent when there is a clear, timely reason you have allowed (such as a pending follow-up, work you asked it to do on its own, or a fitting check-in) that is not already covered by an upcoming routine or recent run. It waits **15 minutes** after each wake-up finishes, respects late-night quiet hours (**11:00 PM to 7:00 AM** local time unless you chatted recently), and stays paused whenever local AI is not ready, you are actively chatting, an image is generating, or a local task is working without waiting for you.
- **Recorded wake-ups:** Whenever the check-in does wake your agent, it works quietly in the background just like a routine and leaves a read-only record in **Past runs**, only messaging you in the main chat if it has something timely and worthwhile to share.

## Validation status

Automated unit tests cover durable storage, schedule and time zone calculations (including daylight saving time and varied times), the routine scheduler and isolated background runner, hand-off routing and stopping, the once-a-minute check-in decision loop and its quiet and cooldown rules, public Kadan API routes and error cleanup, and the sidebar, routine form, routine and run pages, and pet animation with mocked boundaries. Live end-to-end runs with local inference, tasks, and real clocks are verified manually by the project owner.

See [Routines architecture](../../architecture/kadan/routines.md) for service boundaries, storage contracts, and runner design.
