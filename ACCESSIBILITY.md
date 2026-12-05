# Accessibility Verification (WCAG 2.2 AA)

RoyaleVoice AI is designed for players who need hands-free or low-dexterity alternatives to rapid touchscreen controls.

## Implemented Accessibility Features

1. **Hands-Free Voice Operation & Echo Prevention**: Full start/stop listening, spoken command execution, emergency stop by voice (`"Emergency stop"`), and offline spoken confirmations/errors (`pyttsx3`) gated so TTS never triggers the microphone.
2. **Text & Click Alternatives**: Every voice command can be typed (`#command`), triggered via quick buttons, or drafted by clicking cards in the current hand.
3. **Keyboard Navigation, Focus Trap & Focus Restoration (WCAG 2.4.3 / 2.4.7 / 2.4.11)**:
   - Skip-to-main-content link (`.skip-link`) jumping to `#main-content`.
   - High-visibility `3px solid #b6ef97` `:focus-visible` outlines on buttons, links, inputs, textareas, and selects.
   - Modal dialogs (`#settings-dialog`, `#history-dialog`) trap `Tab` / `Shift+Tab` inside the dialog and restore focus to the triggering element upon close (`frontend/a11y.js`).
4. **Screen-Reader Semantics & Live Announcements (WCAG 1.3.1 / 4.1.3)**:
   - Landmark structure (`<aside>`, `<main>`, `<header>`, `<nav>`, `<footer>`).
   - Explicit `<label for="...">` associations for every form control and `<select>`.
   - `aria-live="polite"` for transcript & command preview; `aria-live="assertive"` (`role="alert"`) for execution errors and toast notifications.
   - `role="progressbar"` with `aria-valuenow` on the elixir meter.
5. **Non-Color-Dependent Status Indicators (WCAG 1.4.1)**:
   - Activity rows pair color with explicit `✓ OK` / `! ERR` text badges.
   - Health chips and cards pair border states with explicit text labels (`Ready`, `Low elixir / grayed`, `Unrecognized`, `EMERGENCY STOP`).
6. **Verified Color Contrast (WCAG 1.4.3)**:
   - Main text `#f0f2f6` on `#141b23`: **15.47:1**
   - Muted text `#95a1b2` on `#141b23`: **6.62:1**
   - Mint accent `#b6ef97` on `#141b23`: **13.03:1**
   - Primary button `#17270e` on `#b6ef97`: **11.84:1**
   - Danger button `#ffd9de` on `#471b22`: **11.21:1**
   - High-contrast text `#ffffff` on `#0b0f14`: **19.22:1**
7. **Configurable Text Size, Contrast & Motion (WCAG 1.4.4 / 2.3.3)**:
   - Text size selector (`Default 16px`, `Large 18px`, `Extra Large 20px`) persisted in `localStorage`.
   - High-contrast mode toggle (`Contrast: High`) and reduced-motion toggle (`Motion off`) plus `@media (prefers-reduced-motion: reduce)`.

## Verification Method

- **Automated `axe-core` + `jsdom` Audit (`tests/frontend_a11y.test.cjs`)**: Runs `axe.run()` with tags `wcag2a`, `wcag2aa`, `wcag21aa`, `wcag22aa` against the rendered DOM and verifies **0 accessibility violations** (`color-contrast` verified separately via relative luminance math above since `jsdom` does not paint pixels).
- **Interactive UI Tests (`tests/frontend_a11y.test.cjs`)**: Verifies contrast toggle, reduced-motion toggle, text-size scaling, dialog focus trap/restoration, command execution, and emergency stop controls.
