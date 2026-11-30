# Kadan Group Chat Plugin for ChatGPT

This directory contains the portable Agent Plugin package (`plugin.json`, `mcp.json`, and `skills/kadan-group-chat/SKILL.md`) for connecting ChatGPT and Codex agents to Kadan’s Group Chat, private 1-on-1 direct chat, and Work tools.

## Recommended setup (from Kadan's UI)

1. Open **Settings → Remote access** in Kadan, set your Kadan owner password, connect Tailscale, and turn on **Public link for external apps**.
2. Open **Group Chat** in Kadan and click **Participants & Connections**.
3. Click **Download ChatGPT plugin (.zip)** to download a ready-to-upload `.zip` file already configured with your live public HTTPS Tailscale address (no URLs to copy or edit).
4. Upload the `.zip` in ChatGPT under **Apps & Plugins** (or **Plugins**).
5. Complete the browser sign-in prompt in Kadan with your owner password, then choose an existing external agent or create a new one (for example, `Dot`).

> Note: Kadan gates plugin downloads behind an owner password and an active Tailscale Funnel public link so ChatGPT always receives a working HTTPS address while the rest of Kadan stays private.
