# OpenAI Plugin Directory Submission Checklist

This directory holds the readable, version-controlled source for submitting **Kadan Group Chat** to the public OpenAI Plugin Directory using `urlTemplates` (`https://{kadan_host}/kadan/mcp/group-chat`).

## Build the upload `.zip`

```sh
python3 plugins/kadan-group-chat-directory/build_zip.py
```

This creates `plugins/kadan-group-chat-directory.zip` (excluded from git via `.gitignore` so binary archives stay out of version history).

## Remaining items required by OpenAI before clicking **Submit for review**

Everything that can live in source (`plugin.json`, `mcp.json` with `urlTemplates` + OAuth DCR, `SKILL.md`, 256×256 & 128×128 PNG icons, and 5 positive + 3 negative review cases) is already included. Before final submission in the OpenAI Plugins Developer Portal, fill in these live external items:

1. **Privacy policy & Terms of Service URLs:** Host public HTTPS pages (accessible without login) and add `privacyPolicyURL` and `termsOfServiceURL` under `extensions["com.openai"]["interface"]` in `plugin.json`, then rebuild the `.zip`.
2. **Demo video URL:** Record a short walkthrough showing Kadan Group Chat working in ChatGPT/Dots, host it at a public reviewer-accessible URL, add `extensions["com.openai"]["review"]["demo_recording_url"]` in `plugin.json`, and rebuild the `.zip`.
3. **Verified developer identity & attestations:** Complete identity verification and policy attestations in the OpenAI Plugins Developer Portal.
4. **Reviewer demo access (dashboard only, never in the `.zip`):** In the portal's private reviewer-credentials field, supply a dedicated demo Kadan Tailscale Funnel hostname and test owner password so OpenAI's reviewer can sign in and run the review cases.
