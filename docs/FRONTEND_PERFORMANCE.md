# Frontend performance notes

Measured findings from the 11 Dec 2026 audit. Each entry says what was tried, what
it cost, and what to do instead. Lighthouse mobile, live site, 4x CPU throttle.

## Stylesheets: only refresh.css may be deferred

`refresh.css` loads with `media="print" data-defer-media="1"` and is flipped to
`all` on load. That is safe: it is cosmetic overrides on top of the layout.

`spacing-scale.css` and `type-scale.css` must stay render-blocking. Deferring
them the same way was measured on 11 Dec:

| | CLS at 390 | CLS at 1440 |
|---|---|---|
| both blocking | 0.013 | 0.015 |
| both deferred | 0.128 | 0.135 |

They carry the type and spacing scale, so the page lays out at one size and then
re-lays-out when they land. The deferral buys about 150 ms of first paint and
costs ten times the layout-shift budget. Do not retry it.

## JavaScript: the workspace bundle must stay lazy

`app-inline-1/2/3` (43.7 KB) were loaded on every visit by an unconditional
`__loadInlineAppBundles()` call at the end of `inline-index-7.js`. Lighthouse
attributed 37.7 KB of that to unused code on the landing page. Removing the call
took the mobile score from 65 to 73-76, TBT from 1.70 s to 0.77-0.84 s, transfer
from 509 KB to 384 KB, and Style & Layout from 3.06 s to 2.02 s.

The bundles now load on: first pointer or key interaction, any control click
through `__ready`, the copilot pill, and the launch control. If a new control is
added that needs a bundle before any of those, it must call
`window.__loadInlineAppBundles()` itself.

## Layout shift: reserve the boxes the webfont swap moves

The fallback face is wider or narrower than Hanken Grotesk depending on the
element, so text reflowed when the font arrived. Fixed so far: the theme toggle's
glyphs (nav height 16 px), the disclaimer banner (83 -> 100 px at 390), the hero
headline box, and the hero's call-to-action labels. Raw layout-shift score fell
from 0.043 to 0.013 at 390 and 0.045 to 0.015 at 1440.

Still open: Lighthouse reports 0.101 CLS on mobile and names the hero's
`div.max-w-6xl`. Setting `display=optional` on the Google Fonts URL removes it
(raw CLS 0 at 390, 0.003 at 1440) but means a first visit renders in the fallback
face, because the webfont is not allowed to swap in after first paint. That is a
typography decision for the owner, not a performance default.


## Judge this page on a median, never on one run

Five consecutive Lighthouse mobile runs of the same build on the same machine
scored 90, 89, 77, 87 and 77 - a 13-point spread, with TBT between 353 ms and
911 ms. A single run is not evidence about a change. Quote the median and the
range of at least five runs, and quote the stable figures (CLS, the other three
categories, DOM node count, transfer size) as fact instead.

Measured that way, the deferred-scripts experiment below is a small loss, not a
win.

## Scripts: deferring the eleven small landing scripts does not help

Measured with five runs on each side, same machine, same conditions:

| build | scores | median | TBT median |
|---|---|---|---|
| scripts blocking | 90, 89, 77, 87, 77 | 87 | 451 ms |
| scripts deferred | 87, 84, 86, 84, 82 | 84 | 500 ms |

Deferring moved the parse work from before first paint to after it, which is
inside the window Total Blocking Time measures, so the work still counted and
the median came out slightly worse. Do not retry it.

## What is left

- Unused CSS 24 KB: `main.css` 12.6 KB of 14.6 KB transferred, `tailwind.css`
  12.4 KB of 17 KB. The stylesheets are checked in prebuilt and there is no
  Tailwind build step, so this is hand-pruning against measured matches.
- The landing's control-plane replica is 439 of the document's 1759 nodes; it
  already carries `content-visibility: auto`, which bought 0.39 s of layout time.
