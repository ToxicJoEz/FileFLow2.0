Desktop styles have one owner per component or page. Keep base, hover, selected, disabled and responsive rules together in that owner's file.

- `_variables.scss`: theme tokens.
- `_base.scss`: reset, typography, focus treatment and shared action classes.
- `_motion.scss`: shared spinner animation.
- `components/`: shell, navigation, backgrounds, overlays and statistics.
- `pages/`: each page's layout and controls.

Do not add another late-loaded redesign or theme override sheet. Change the owning rule instead. Avoid blanket effect suppression; remove an unwanted effect where it is declared. Global `!important` is reserved for the reduced-motion accessibility override.

The approved grid and purple orbs live in `_appLayout.scss` and `_gridPulses.scss`. Matrix styling and its pulse animation live in `_matrixBackground.scss`.

Page headings use `PageHeading.jsx` and `_pageHeading.scss` for typography, section icons and spacing. The page gutters use shared variables from that stylesheet. Home gives the greeting and name equal size and weight, with the name in gold; do not split or color individual letters. Keep header typography out of page-specific partials.

Preserve the original split login page (brand/artwork on the left, form on the right); it owns its heading in `_login.scss`. Home plays its centered greeting/name intro once per authenticated app session and shares the greeting/name layout IDs with the docked header. Preserve these presentations, Profile’s diagonal/orb identity card, latest news, and full Quick Access cards when editing copy.
