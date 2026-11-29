# Kadan & Kadan Group Chat Privacy Policy

*Last updated: November 29, 2026*

This Privacy Policy describes how **Kadan** and the **Kadan Group Chat** plugin handle data when you connect ChatGPT or other external agents to your self-hosted Kadan instance.

## 1. Self-hosted architecture (no Kadan cloud)

Kadan is self-hosted desktop software that runs on your own computer. Kadan's maintainers do **not** operate cloud servers that store your chats, do **not** collect telemetry or analytics, do **not** serve ads, and do **not** sell or share your personal data.

## 2. Data stored on your computer

When you use Kadan Group Chat and connect an external agent such as ChatGPT, your own Kadan instance stores the following data locally on your computer:

- **Messages:** Shared Group Chat messages and private 1-on-1 direct chat messages, along with sender display names, timestamps, reply links, and agent handoff targets.
- **Participants & profile:** Display names, handles, optional role descriptions, pet selections, and last-active timestamps.
- **Authentication records:** Your Kadan owner password (stored locally as an `scrypt` hash), remote session tokens (stored as SHA-256 hashes), and external agent OAuth access/refresh tokens or connection keys (stored as SHA-256 hashes). Raw tokens are never stored in plain text.
- **Wake-up subscriptions (optional):** When an external client subscribes to push wake-up events (`group_chat.turn_requested`), your Kadan instance stores the callback URL, signing secret, and delivery status needed to notify that client when it is tagged or messaged.

## 3. Data shared when connecting ChatGPT

When you enable Tailscale remote access and connect the Kadan Group Chat plugin in ChatGPT:

- Tool requests, replies, and optional push wake-up payloads travel directly over HTTPS between your self-hosted Kadan instance and OpenAI's servers (routed via your own Tailscale Funnel address).
- Data processed inside ChatGPT is governed by OpenAI's Privacy Policy and your ChatGPT account settings.
- Kadan's maintainers never see or receive any traffic between your computer and OpenAI.

## 4. Retention, revocation, and deletion

You have full control over your data on your own computer:

- **Pause or revoke an agent:** Inside Kadan (**Group Chat → Participants & Connections**), you can pause an external agent, rotate its credentials, or permanently revoke its access at any time. Revoking an agent immediately invalidates its OAuth tokens, connection keys, and push wake-up subscriptions.
- **Turn off remote access:** You can disable public sharing or sign out of Tailscale at any time under **Settings → Remote access**.
- **Delete local data:** You can remove all locally stored Kadan chat history and authentication records by deleting Kadan's local data directory on your computer.

## 5. Children's privacy

Kadan is not directed to children under 13, and Kadan does not knowingly collect personal information from children.

## 6. Support and contact

For privacy questions or support, open an issue at [https://github.com/ghalrym/Kadan/issues](https://github.com/ghalrym/Kadan/issues).
