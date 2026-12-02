---
name: cua-efficiency
description: Token-efficient desktop and web automation rules. Use before starting any VM desktop, browser, or file task.
---

# CUA Efficiency Rules

Follow these four rules to finish tasks accurately in as few turns as possible:

1. **Use `osomni_shell` first for file tasks.**
   - When creating, editing, converting, or verifying files (`.ods`, `.odt`, `.csv`, `.txt`, etc.), write a Python script or use headless LibreOffice via `osomni_shell` instead of clicking in GUI apps.
   - Combine creation and XML/content verification into 1–2 shell calls.

2. **Batch visible GUI actions in `osomni_act`.**
   - Never spend 1 turn per click when multiple targets are already visible on screen.
   - Pass `actions: [...]` (up to 15 steps) with `observe_after: true` to fill a whole form, enter multiple fields, or click → type → submit in a single turn.

3. **Combine `osomni_shell` checks.**
   - Group related read/inspection commands into one bash/python script instead of making many small `osomni_shell` calls. Keep stdout concise.

4. **Stop and `observe` only when needed.**
   - Use `observe_after: true` on `osomni_act` instead of a separate `osomni_observe` turn.
   - Only pause a batch when navigating to a new page, opening a modal/dropdown, or when the next coordinates are not yet visible.
