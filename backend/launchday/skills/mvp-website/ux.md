# UI/UX implementation principles

Adapted from the user's installed ui-ux-pro-max skill and its accessibility, interaction, layout and React guidance. The app's host UI remains React; generated standalone websites use native HTML/CSS/JS to work without dependencies. If a later artifact format uses React, use semantic components, stable keys, cleanup effects, controlled forms and minimal dependencies.

Priority order: accessibility, usable interactions, performance, business-appropriate visual direction, responsive layout, typography and color, purposeful motion, forms and navigation.

- Design tokens belong in CSS variables: surfaces, text, accent, focus, spacing, radii and durations. Use one coherent type scale and readable 16px or larger body text.
- Aim for at least 4.5:1 body-text contrast and 3:1 large-text contrast. Do not use color alone to convey state. A model assertion is not a measured contrast check.
- Provide semantic navigation, main and footer landmarks, one H1, ordered headings, a skip link and visible keyboard focus. Every meaningful image and icon-only control needs an accessible name.
- Use native buttons, links and form controls. Associate visible labels with fields. Keep errors near their fields and announce submission feedback through role=status or aria-live. Preserve input after validation errors.
- Make primary touch controls comfortably usable, ideally 44px high, with space between targets. Do not rely on hover, drag or animation to expose required information.
- Use mobile-first layout, fluid type and bounded containers. Test the composition mentally at 375, 768 and 1440px; do not hide overflow as a substitute for fixing it. Do not disable zoom.
- Reserve visual space, limit oversized assets and avoid scroll listeners/layout thrashing. Animate transform/opacity sparingly and respect prefers-reduced-motion. Never hijack scrolling.
- Show local demonstration boundaries honestly. No simulated success that implies data was submitted remotely. No account, payment or booking feature unless actually implemented.
- Each visible control must work, disclose its unavailable state or be omitted. Keep navigation predictable and escape routes obvious.
