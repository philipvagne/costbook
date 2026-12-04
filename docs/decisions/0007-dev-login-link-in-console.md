# 0007: Dev-only login link printed in the API terminal

**Context:** The email-link login needs to send an email. A real email service is a later decision (M7). CLAUDE.md says never to log tokens, and a login link contains a token.

**Choice:** In development only, a `ConsoleEmailSender` prints the login link in the API terminal. Guardrails:

- It is used only when `APP_ENV=development`.
- The app **refuses to start** with the console sender when `APP_ENV` is anything else. A test proves this.
- It prints only the link, not the email address.
- Tests use a separate fake sender that remembers the message, so no link is printed in test output.

**Why:** It lets the whole login flow be built and checked by hand with no email account or service. The token is short-lived (15 minutes), single-use, and the log is the developer's own terminal. This is a deliberate, narrow exception to the "never log tokens" rule; the rule stays in force everywhere else.
