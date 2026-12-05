# Accessibility Verification (WCAG 2.2 AA)

RoyaleVoice AI is designed for players who need hands-free or low-dexterity alternatives to rapid touchscreen controls.

## Implemented Accessibility Features

1. **Hands-Free Voice Operation & Echo Prevention**: Full start/stop listening, spoken command execution, emergency stop by voice (`"Emergency stop"`), and offline spoken confirmations/errors (`pyttsx3`) gated so TTS never triggers the microphone.
2. **Text & Click Alternatives**: Every voice command can be typed (`#command`), triggered via quick buttons, or drafted by clicking cards in the current hand.
3. **Keyboard Navigation & Focus Visibility (WCAG 2.4.7 / 2.4.11)**:
   - Skip-to-main-content link (`.skip-link`) jumping to `#main-content`.
   - High-visibility `3px solid #b6ef97` `:focus-visible` outlines on buttons, links, inputs, textareas, and selects.
   - `Enter` submits commands; `Escape` closes modal dialogs cleanly.
4. **Screen-Reader Semantics & Live Announcements (WCAG 1.3.1 / 4.1.3)**:
   - Landmark structure (`<aside>`, `<main>`, `<header>`, `<nav>`, `<footer>`).
   - Explicit `<label for="...">` associations for every form control and `<select>`.
   - `aria-live="polite"` for transcript & command preview; `aria-live="assertive"` (`role="alert"`) for execution errors and toast notifications.
   - `role="progressbar"` with `aria-valuenow` on the elixir meter.
5. **Non-Color-Dependent Status Indicators (WCAG 1.4.1)**:
   - Activity rows pair color with explicit `✓ OK` / `! ERR` text badges.
   - Health chips and cards pair border states with explicit text labels (`Ready`, `Low elixir / grayed`, `Unrecognized`, `EMERGENCY STOP`).
6. **Configurable Text Size, Contrast & Motion (WCAG 1.4.4 / 2.3.3)**:
   - Text size selector (`Default 16px`, `Large 18px`, `Extra Large 20px`) persisted in `localStorage`.
   - High-contrast mode toggle (`Contrast: High`) raising borders and foreground contrast.
   - Reduced-motion toggle (`Motion off`) plus `@media (prefers-reduced-motion: reduce)` cancelling all animations and transitions.

## Verification Method

- **Automated Checks (`tests/server.test.cjs`)**: Verifies `<html lang="en">`, skip link, `<main>` landmark, `aria-live` polite/assertive regions, and presence of emergency stop, mic select, text-size, contrast, and motion controls.
- **Manual Audit**: Inspected all CSS rules (`styles.css`), focus states, ARIA attributes (`index.html`), and DOM updates (`app.js`) against WCAG 2.2 AA criteria.
