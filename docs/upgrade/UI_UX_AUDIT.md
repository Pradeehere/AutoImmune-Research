# Interface: before and after

For the project team and examiners. Checked on 21 December 2026 in Chromium, Chrome, Firefox and WebKit.

## What was wrong and what changed

| Problem before | Now | Checked by |
|---|---|---|
| Opening a run far down the list showed an empty page | List and detail scroll separately; the detail opens at its top | `console.e2e.mjs` |
| On a phone the detail was 0 px wide and there was no menu | One column with a back button, and a menu button | same, seven widths |
| A reviewer approved without seeing the patch | Patch, gate results, log ends, risk reasons and digests on one page, with a confirmation step | `release.e2e.mjs` |
| A reload lost the session, the job and the selected run | Sign-in survives a reload; every record, filter and page has its own address | `operations.e2e.mjs`, `console.e2e.mjs` |
| No list of jobs, patches or releases; patches needed the command line | Nine operations pages with search, filters and pages; upload in the browser | `operations.e2e.mjs` |
| "ANALYSE: PASS" was shown while the check failed | "PASS at export", or "OUTDATED" when newer runs exist or the evidence file changed since | component tests |
| The landing page began with a long scroll animation and pale text | Purpose, a recorded result and two buttons on the first screen | screenshots |
| Unknown addresses showed the landing page | A "no page at this address" page | `console.e2e.mjs` |
| 5.7 MB of data before anything appeared | 48 kB first, then each run when it is opened | [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md) |

A second, separate review of the whole interface found 20 more problems. All are fixed, and each has a check. The ones a user would notice most:

| Problem before | Now | Checked by |
|---|---|---|
| A filter hid the open record in the list, but its detail stayed on screen | The filter closes it; a link to a record outside its own filters says so | `checks-research.mjs`, reviews 1 and 2 |
| A failed gate said only "fail" | It names what failed and links the recorded log | review 8 |
| The operations overview could say that nothing waits when it had failed to read the list | It says what it could not read | `checks-operations.mjs`, review 6 |
| A comment written for an approval was still there in the rejection | Each decision starts empty | review 12 |
| Labels in the charts were cut off or too pale | Readable in both themes | review 13 |
| Every page had the same browser tab title | Each page names its tab, and the keyboard focus moves along | reviews 14 and 15 |
| An open record was cut off on a phone | It fits | review 16 |
| The animated header made the page slow in WebKit | It becomes a still header when its frames are slow | `checks-research.mjs` |
| Safari's engine downloaded the evidence file (about 700 KB, 48 KB compressed) twice on every first visit | The page fetches it once itself and hands it to the app | `checks-research.mjs`, `console_data.test.tsx` |
| The overview page had two large empty areas on a desktop screen | Rearranged | screenshot |
| On a computer with wider letters, as on GitHub's Linux machines, the product name lay under the status badge on phones, and the navigation under the buttons on small laptops | The header measures whether its labels fit, and shows icons where they don't | `checks-research.mjs`, with narrow and wide letters |
| On a phone, wide tables ended between two columns and looked complete | The policy table fits a phone; every other table that is cut off says so and fades at the edge | `checks-research.mjs` |
| "Deployment not recorded (unknown)" was hard to understand | "Unknown whether it was deployed" | component tests |

The identity stayed: name, colours, font, light and dark theme, and the glass navigation bar.

**Found while choosing the screenshots for this report:** on phones the analysis badge covered the product name, and the filter boxes cut off their text ("All Fau"). My checks had missed both, because they only looked for sideways scrolling. Both are fixed, and a new check in `layout.mjs` failed on the old build and passes on the new one.

## Screenshots

| Screen | Before | After |
|---|---|---|
| Landing, desktop | [before](evidence/screenshots/before-landing-1440.png) | [after](evidence/screenshots/after-landing-1440.png), [phone](evidence/screenshots/after-landing-390.png) |
| Explorer, phone | [before](evidence/screenshots/before-explorer-390.png) | [after](evidence/screenshots/after-explorer-390.png) |
| Inspector, phone | [before](evidence/screenshots/before-inspector-390.png) | [after](evidence/screenshots/after-inspector-390.png) |
| Operations, desktop | [before](evidence/screenshots/before-operations-1440.png) | [after](evidence/screenshots/after-operations-1440.png) |

Research console: [overview](evidence/screenshots/after-overview-1440.png), [explorer](evidence/screenshots/after-explorer-1440.png), [explorer, dark](evidence/screenshots/after-explorer-dark-1440.png), [results](evidence/screenshots/after-results-1440.png), [validation cost](evidence/screenshots/after-cost-1440.png).

Operations: [review before approval](evidence/screenshots/after-review-1440.png), [the same on a phone](evidence/screenshots/after-review-390.png), [rolled-back release](evidence/screenshots/after-rolled-back-1440.png), [phone menu](evidence/screenshots/after-phone-menu-390.png), [tablet](evidence/screenshots/after-explorer-768.png), [dark theme](evidence/screenshots/after-results-dark-1366.png), [connection lost](evidence/screenshots/after-reconnecting-1366.png).

## Sizes and accessibility

| Check | Result |
|---|---|
| Browser engines | The complete console suite and the check of earlier defects pass in Chromium, Firefox and WebKit on Linux, and in Chrome on Windows |
| Widths 320, 375, 390, 768, 1024, 1440 and 1920 px | No sideways scrolling, no overlapping header parts, no cut-off filter text |
| Automatic accessibility check (axe, WCAG 2.2 A and AA) | No violation on the 9 public pages in both themes, and none on the signed-in pages |
| Keyboard | Skip link, visible focus, dialogs keep the focus and close with Escape |
| Reduced motion | Animations stop; the pages work the same |
| States | Loading, empty, error with retry, no result, signed out, connection lost and "no worker" each have a text |

## Not checked

- Real phones, and Safari itself. WebKit is its engine, but not the same program.
- A screen reader. Automatic checks find only a part of accessibility problems.
- Users who don't know the project. No usability test was made.
