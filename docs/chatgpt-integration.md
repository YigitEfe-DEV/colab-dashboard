# ChatGPT integration

What can and cannot be done with a ChatGPT account from Colab Dashboard or T3 Code. Checked against
OpenAI's documentation on 12 December 2026.

## Supported

- **T3 Code threads on a ChatGPT account.** In T3 Code: Settings → Providers → Add provider → Codex
  → **Connect a ChatGPT account**. T3 Code's server holds the connection and runs the thread's
  Codex runtime on the user's plan. This is the supported way to reuse an authenticated ChatGPT
  session.
- **ChatGPT as an outside agent of T3 Code.** T3 Code exposes an OAuth `/mcp` endpoint; ChatGPT
  connects to it as a custom remote MCP server. The direction is ChatGPT → T3 Code.
- **Sign in with ChatGPT.** OAuth 2.0 Authorization Code with PKCE and OpenID Connect. It grants
  identity and, optionally, plan-funded use of the Responses API. Plan-funded usage is open to
  open-source projects, locally run personal projects and selected private apps; identity-only
  sign-in is limited to selected commercial partners.

## Not supported

- **No access to ChatGPT conversations or memories.** OpenAI's cookbook states that neither
  capability of Sign in with ChatGPT "grants access to their ChatGPT conversations", and the Help
  Center says plan sharing "does not by itself give the app or site access to your ChatGPT
  conversations or memories."
- **No embedding of `chatgpt.com`.** The site does not allow framing, and loading a signed-in
  session in a frame or scraping it is not a supported integration.
- **No ChatGPT panel ships with Colab Dashboard or this integration.**

## What a ChatGPT panel could be

- A T3 Code thread surface pinned to the ChatGPT-account Codex connection. No new authentication is
  needed, and T3 Code already provides the connection.
- A launcher that hands off to the user's ChatGPT app or `chatgpt.com` in their own browser. That
  is a handoff, not an embedded panel.

Anything else would need an OpenAI API key (billed separately from a ChatGPT plan) or an
unsupported workaround, so it is out of scope.

## Sources

- [Integrating Sign in with ChatGPT in your open-source app](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt)
- [Sign in with ChatGPT: on your website](https://developers.openai.com/siwc/website)
- [Using your ChatGPT plan in other apps and sites](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)
