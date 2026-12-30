# Decisions

The main choices in this project, what else was considered, and why.

## How AI was used and checked

**Direct**
- I planned and reviewed with Claude, and Claude Code wrote most of the code.
- Work was done in small steps, each with clear rules, expected results and checks. The standing rules are in [CLAUDE.md](CLAUDE.md).
- Each step had to report what failed and what the AI decided on its own.

**Verify, by me**
- I compared five random records from five different PDFs with the database. All matched.
- I used the app as two different patients to confirm the same doctor and time cannot be booked twice.

**Verify, automated**
- Tests for both tasks: 72 backend, 27 frontend and 20 automation.
- A fresh clone following only the README.
- Expected row counts for three PDFs, set before the parser ran.

**Refine**
- The first idea or the AI's suggestion was changed for [the unique key, Excel dates and `PRODUCT APPROVED`](#automation). The [`Ongoing` status](#booking-app) came from using the app myself.

## Automation

**A record is unique by meeting number + registration number + status.**
- First idea: the registration number alone.
- Why not: DCA425 to DCA427 have 1,672 rows but only 1,662 different numbers, so 10 real records would have been lost. For example, one product can have a site change and a renewal in the same meeting.

**A document that fails any check is rejected completely, and tried again on the next run.**
- Alternative: save the good rows.
- Why not: the document would look finished, and nobody would notice the missing rows.

**Excel serial dates are converted, with a warning, and the original value is kept.**
- First rule: never guess.
- Why it changed: one row in DCA418 had `45784` and `47610`, so all 403 rows of that document were rejected. The two numbers convert to dates exactly 5 years apart.

**Two rows that said only "PRODUCT APPROVED" are classified as NEW.**
- Suggested by the AI: leave their type empty.
- Why I did not accept that: they would be missing when filtering for new products.
- Evidence: the year and month in the registration number matched the meeting for all 3,380 known new products, and for none of the 9,368 other rows.
- The rule also requires the registration date to be the meeting date. Otherwise the type stays empty, with a warning.

## Booking app

**Double booking is stopped by unique indexes in the database.**
- Alternative: only a check in code.
- Why not: two requests can both see a free slot at the same moment.

**Changing the time updates the same record in one step.**
- Alternative: cancel, then book again.
- Why not: the patient could lose the old slot and not get the new one.

**Login, cancel and change time were added, although not required.**
- Why: a patient would expect them.

**An `Ongoing` status was added.**
- Why: I used the app myself and found the status confusing.

**There is no doctor view.**
- Why: this portal is for patients.
