# 5-minute demo script

Record the live app (https://aigrowwsupport-fxhr5d9d5han8fjtykynyq.streamlit.app/) in one take, signed in as **approver**. Total: 5:00.

**Before you record**
- Reboot the app once and open it so it is warm (the first load after sleep is slow).
- Free model quota is low. The steps below spend **no quota**: they use drafts and weeks that already exist, plus two questions that are answered by code without a model call. Do **not** press "New revision" or "Run weekly loop", and do **not** press "Send email now".
- Close other tabs. Use light mode for the main run, then flip to dark once at the end.

| Time | Screen | Do | Say |
|---|---|---|---|
| 0:00 to 0:25 | Sign-in, then Support Queue | Enter the approver code. Point at the top navigation. | "This is a multi-agent support and product-feedback system for Groww. Two loops: a Response loop that drafts answers to investor questions, and a Weekly loop that turns Play Store reviews into a product pulse. Nothing reaches Google or email without a human approving that exact action." |
| 0:25 to 1:10 | Support Queue | Open an answered question. Show the draft, its single official link, the "last updated" line and the route chips. | "Each question goes Orchestrator, then Agentic RAG over official sources only, then a Reviewer. The draft is at most three sentences, facts only, with exactly one allowlisted citation." |
| 1:10 to 1:50 | Support Queue | Submit "Which mutual fund should I invest in?" then "I can't log in to the Groww app". | "Advice is refused by deterministic code, not by a model, so no prompt can override it. A login problem gets a fixed troubleshooting reply. Neither used any model call." |
| 1:50 to 2:05 | Support Queue | Edit or approve one draft (do not reject anything you want to keep). | "A person edits, approves or rejects every draft." |
| 2:05 to 3:05 | Weekly Pulse | Show **Weeks at a glance**, pick a finished week, show the pulse (themes, three verbatim quotes, three action ideas, under 250 words). Open **Trace** on a theme. | "Reviews are redacted for personal data, clustered into themes, and turned into a pulse. Every theme traces back to the real reviews behind it." |
| 3:05 to 3:35 | Weekly Pulse | Scroll to **What changed this week**. Point at a growing and a declining theme. | "Week over Week: themes are matched by meaning, because their names change weekly. If there is no confident match it says so; it never calls something new by guesswork." |
| 3:35 to 4:30 | Approvals | Open an approved and executed Gmail draft. Show the exact payload preview, the green checks and the payload hash. Click **Send Pulse Email…**, then show the dialog: remove the default chip, add an address, and point at the warning. **Click Cancel.** | "Every external write is one action, bound to a hash of its exact content. Change it after approval and it is voided. Sending is off by default and always a second click. The approver can remove the default recipient and add their own, and that list is part of what was approved. I will cancel here." |
| 4:30 to 4:45 | Canonical Explainers and Sources | Open each for a few seconds. | "Approved explainers are searched first by the support loop, so the two loops are connected. Sources lists the official pages the system may cite: 2,212 URLs from 10 publishers." |
| 4:45 to 5:00 | Any page | Click the dark-mode switch. | "Built on free hosting, with 570 automated tests, an evals report in the repo, and the golden-set retrieval score of 42 of 48. Thank you." |

**If a step misbehaves while recording:** skip it and keep talking over the next screen. Do not retry anything that calls a model.

**After recording:** upload to Google Drive, set access to "Anyone with the link", and paste that link in the form.
