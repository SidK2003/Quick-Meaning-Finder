# TxtSense design guide

TxtSense helps people understand a passage without losing their place. **Keep the
selection and its meaning in the same view.** On the [website](https://sidk2003.github.io/TxtSense/),
show that relationship in a real reading scenario. In Windows, let the answer
take most of the space and keep commands around its edges.

## Design preferences inferred from the existing UI

These are working defaults for TxtSense, inferred from repeated choices across
the site and app. They are not confirmed personal preferences for other projects.

- **Cool charcoal, warm paper, a little gold.** Use several near-black shades to
  separate surfaces. Warm off-white carries the text. A muted blue-gray marks
  selected text. Reserve gold for the few things the eye should find first.
- **A literary feel on the website.** Pair a closely spaced sans serif with a
  short italic phrase. Leave room around the headline and let one interactive
  passage demonstrate the product. Avoid repeating decorations in every section.
- **A compact Windows reading tool.** Use familiar system type, left-aligned text,
  quiet controls and a thin divider. Keep the surrounding document visible.
  Avoid big branded headings, oversized pills and persistent chat panels here.
- **Show the useful result.** A highlighted sentence and a simpler paraphrase
  communicate more than a generic AI symbol. Use plain verbs such as Explain,
  Ask, Save and Follow Up. Say when a feature needs local AI. Keep the offline
  dictionary useful and visible on its own.

For exact implementation details, follow [website CSS](docs/style.css) and
[Windows styles](src/ui_style.py). Reuse their variables and constants. The
website illustrations show the intended composition, but the current
[popup code](src/popup_ui.py) determines the shipping controls.

## Color by purpose

| Purpose | Website | Windows |
| --- | --- | --- |
| Main background | `#070809` | `BG_CARD #191C20` |
| Raised surface | `--surface #191C20` | `BG_HEADER #20252B` for grouped areas |
| Main text | `--text #F7F6F1` | `TEXT_PRIMARY #F1F0EB` |
| Secondary text | `--muted #AFB5BC` | `TEXT_MUTED #AFB5BC` |
| Warm accent | `--gold #E9C58E` | `BRASS #DDB577` |
| Selection | `#465B67` with white text | `BG_SELECTION #465B67` in styled controls |
| Keyboard focus | `#F2D49E`, 2px outline, 5px offset | `FOCUS_RING #F2D49E` |
| Dividers | `--edge #FFFFFF21` (13% white) | `BORDER_COLOR #3B424A` |
| Secondary button → hover | `#101114` → `#20252B` | `BG_BUTTON #252A30` → `BG_BUTTON_HOVER #30373F` |

**Always render “Sense” in the TxtSense wordmark in gold (`#E9C58E`).**
This includes both pages, headers, footers and the final download heading.
The gold magnifier has a transparent lens with warm white reflections.
The website uses a solid gold
download button with dark ink `#18130D`, a `#F4D7A9` edge and `#F7D9AA` hover.
Windows uses brass for the pinned label, answer source and insertion caret.
Use `FIELD_EDGE #7F8992` for input outlines and `TEXT_WARNING #FBBF24` for
warning text. Pair a state color with a label, icon or visible focus outline.

## Typography

### Website

Load the [local fonts](docs/fonts/) with swap. Inter Tight is variable
(100–900), with Segoe UI and sans-serif fallbacks. Instrument Serif is italic
400, with Georgia and serif fallbacks. Preserve the font and icon licenses.

| Role | Type and spacing |
| --- | --- |
| Wordmark | “Txt” in Inter Tight 700, 2rem, tracking −0.045em. “Sense” is always gold (`--gold`, `#E9C58E`) in Instrument Serif italic with a 0.045em left gap. Footer base size 1.65rem. |
| Hero and section headings | Inter Tight 590, line height 1.08, tracking −0.041em, balanced wrapping. Default sizes `clamp(3.5rem, 6.95vw, 6.45rem)` and `clamp(2.75rem, 4.7vw, 4.15rem)`. |
| Emphasis | Instrument Serif italic, 1.09em, line height 0.95, tracking −0.022em. Use on the concluding phrase, as in “Stay curious. *Stay in flow.*” |
| Supporting copy | Inter Tight 400, base 1rem/1.5. Paragraphs use 1.6 line height and 0.01em tracking. Hero copy uses 1.125–1.33rem/1.48, up to 28em wide, in `#BCBEC2`. |
| Feature titles and controls | Feature title 1.45rem/550 with −0.025em tracking. Navigation 0.94rem/500. Action buttons 1rem/570. FAQ questions 1.23rem/500. |

### Windows

Tk font sizes are **points**. Use Segoe UI for body text and Segoe UI Semibold
for hierarchy. Keep the web display fonts out of reading cards.

| Role | Tk style |
| --- | --- |
| Answer and input | `BODY_FONT` 11 regular |
| Selected passage title | `TITLE_FONT` 12 semibold |
| Reader's question | `QUESTION_FONT` 11 semibold |
| Commands and hints | `ACTION_FONT` 10 semibold, `HINT_FONT` 10 regular |
| Formatted answer | Bold and italic at 11, headings at 14, 13 and 12 bold |
| Window titles | Language 15, Saved Terms 18, setup 19, all semibold |

## Explanation popup

![A highlighted Riverside Park sentence with its explanation beside it](docs/media/explain.webp)

The preview shows the intended proximity and scale. Its footer has text
buttons. **Use the current icon toolbar** when extending the app. The PDF's
serif text belongs to the example document.

1. **Selection.** Place the small Explain and Ask strip near the selection.
   Use a 1px border, card background, 11px horizontal and 5px vertical label
   padding. Lighten the hovered control. Preserve the shortcuts-only option.
2. **Frame.** Start at 360px wide and expand to fit the toolbar and measured
   content. Use 12px insets, 8px row gaps, 4px control gaps and a 5px resize
   area. Keep header, answer and footer on the same charcoal surface.
3. **Header.** Lead with the selected text. Above 34 characters, shorten the
   display title with an ellipsis and preserve the full selection for copying.
   Keep Pin and × on the right. Change Pin to brass “Pinned” when active.
4. **Answer.** Word-wrap the body and size it for 3–11 lines before scrolling.
   Let readers select text. Hide the scrollbar when everything fits. Keep the
   reader's scroll position if they move up during streaming. Update a
   dictionary result in place when the reader requests AI.
5. **Ask and Follow Up.** Give the Ask field keyboard focus. Keep “Ask anything…”
   muted, with a brass caret and Send on the right. Enter submits. Reveal
   follow-up input within the same card and distinguish the question by weight.
   Keep the conversation, language and pinned state independent per card.
6. **Footer.** Place a 1px rule above a left-aligned row of Copy Answer,
   Copy Selected Text, Save, Retry with AI and Follow Up icons. Center each
   13.5pt [glyph](assets/actions/) in a 22.5pt target with a 4.5pt hover radius.
   Keep the action name on the widget and show the hint inside the card after
   one second of hover. Show setup when needed. Reserve the
   right side for a brass source such as Dictionary or Local AI, or muted
   feedback such as “Working...” and “Saved”. Keep recovery actions nearby.

## Other Windows surfaces

- [Saved Terms](src/saved_terms_ui.py) pairs the heading with a muted count.
  Keep Search, Sort and View together above the list. Use `#20252B` cards with
  `SAVED_CARD_BORDER #2E343C`, a semibold title, regular meaning and muted
  source. Group Copy text and Copy meaning on the left. Separate Remove on the
  right and confirm deletion.
- [Language picker](src/language_ui.py) uses “Explain in”, a short search hint,
  12pt input and 12pt list entries. Support English and native names. Check
  glyphs, line height and clipping with non-Latin scripts.
- [Setup](src/first_run.py) uses dark ttk controls with labeled groups,
  checkboxes, radio buttons and progress feedback. Primary buttons use
  `BG_SELECTION` with `#526976` hover. Preserve the Windows high-contrast
  fallback and [system frame and motion preferences](src/windows_theme.py).
- [Tray](src/tray.py) and system dialogs use familiar Windows conventions.
  Keep checked options, disabled states and separators meaningful. Reuse
  [the app artwork](assets/new%20symbol.png) through [app_icon.py](src/app_icon.py)
  for the tray and windows. Keep native file pickers and confirmation dialogs.

## Website layout and behavior

Follow [the page structure](docs/index.html) and [interaction code](docs/site.js).

- **Header and hero.** Center a wrapper up to 1160px wide at 86% of the page.
  Put the wordmark left and short navigation right. Center the headline,
  supporting sentence and two pill actions. Use 54px minimum height, 25px
  horizontal padding and a 14px gap. Give the demo lower emphasis and a muted duration.
- **Showcase.** Frame the demo with a fine coastline drawing on charcoal.
  The lighthouse beam sweeps gently as the page scrolls and stays still with
  reduced motion. Pair the transparent README magnifier with the wordmark.
  Use an off-white italic hero phrase, retaining the privacy page colors.
- **Examples.** Keep one selectable reading passage up to 850px wide. Use
  blue-gray selection, nearby Explain and Ask controls, and clearly labeled
  sample answers. Label the interactive demo above the passage. Only reveal
  questions and answers supported by the selected text. A word can expand
  to its full sentence through an explicit action. Support dragging, tapping
  and keyboard activation. Keep Explain, Translate and Ask synchronized with
  captions and aria-pressed states. Run `node --test scripts/check_site.cjs`
  to verify the selection examples.
  Use a neutral active background. Keep the screenshot as a no-script fallback.
- **Benefits and FAQ.** Use 72–120px section padding. Place three left-aligned
  benefits under a centered heading with 29px silver [icons](docs/icons/) and
  open space between columns. Give the FAQ heading 42% of the grid. Separate
  disclosure rows with hairlines and rotate the plus 45° when open. Finish
  with a centered download invitation and a quiet, ruled footer.
- **Film.** Open the 16:9 video on demand over `#020303ED` with a 42px round
  close control. Keep native playback controls, Escape, backdrop dismissal
  and the direct MP4 link. Pause and rewind on close.
- **Responsive layout.** At 900px and below, widen the wrapper to 90%. At
  760px, collapse benefits and FAQ to one column and simplify navigation.
  At 560px, give the italic phrase its own line, stack actions, remove the
  demo button fill and border, and let the preview occupy 92%. Check the
  short-screen hero and landscape video rules separately.

## Motion and review

Web controls transition in 200ms. Examples fade in over 380ms and captions
over 300ms. Reveal selection controls in 150ms.
Respect reduced motion by disabling animation, transitions and smooth scrolling.
Windows defaults are 135ms in, 90ms out, 80ms hover, 140ms for the follow-up
field and 320ms for sent text. Honor the Windows animation setting.

Before shipping a visual change, check the affected surface against these examples.

- **Web** — Try a narrow phone and a wide desktop. Tab through navigation,
  examples, FAQ and video. Check visible focus, long captions and reduced motion.
- **Windows** — Check display scaling, long selections, a short dictionary
  answer, a streaming answer, missing AI, retry, pinning and Ask focus.
  Use the isolated UI checks in [AGENTS.md](AGENTS.md).
- **New components** — Start with the closest existing control. For example,
  a new popup action should fit the icon row and have a clear hint. A new
  website benefit should fit the icon, title and paragraph pattern. Update
  this guide when a deliberate change establishes a new shared convention.
