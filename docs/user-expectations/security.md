# Security and remote access

Kadan protects remote access with a single owner password while keeping local use on the computer running Kadan automatic.

## Owner sign-in for remote access

Kadan, Tsuchi, and the Combined API work together to manage owner sign-in and remote sessions:

- **Local use stays seamless:** Opening Kadan on the computer that hosts it does not ask for a password.
- **Remote access is blocked until set up:** Before an owner password is created, requests from another device, browser, or network address are rejected and instructed to set up an owner password on the host computer first.
- **Set up and manage in Settings:** On the host computer, the owner creates, changes, or removes the owner password under **Settings → Remote access** (available in both Kadan and Kadan Server). Passwords must be at least 8 characters long and cannot be only spaces.
- **Changing or removing the password:** Changing the password from a remote device requires entering the current password. On the host computer, the owner can reset or remove the password directly. Changing the password signs out other remote devices by default; removing the password signs out every remote device and blocks remote access until a new password is created.
- **Signed-in devices and session revocation:** Signed-in remote devices stay signed in across reloads and appear under **Settings → Remote access → Signed-in devices**, where the owner can sign out a single device or sign out all remote devices at once. Signing out or revoking a session takes effect immediately.
- **Sign-in protection:** Repeated incorrect password attempts are temporarily slowed down and report a clear message asking the user to wait before trying again.
- **Connecting external apps:** Approving an external app connection on the Group Chat approval screen also requires being signed in as the owner when accessed remotely. The approval screen shows which destination the app will return to before you approve. Once signed in, external apps connect only to Group Chat and their own private chat with their own granted credentials, never to the rest of Kadan.
- **Public internet isolation for Group Chat connections:** When Kadan is exposed to the public internet through a public HTTPS tunnel such as Tailscale Funnel so cloud apps like ChatGPT can reach Group Chat, only the Group Chat connection, discovery, and owner approval flow are reachable over that public address. The rest of Kadan—including the web interface, chats, files, settings, storage, and inference services—remains unreachable from the public internet even with a signed-in browser session, while continuing to work normally locally and over a private network (such as a Tailnet or LAN) once signed in.
- **Public connection abuse protection & immediate revocation:** Repeated failed connection attempts, invalid sign-in requests, or oversized payloads against public Group Chat endpoints are rejected or temporarily slowed down with plain-language messages. Pausing, replacing the connection key for, or revoking an external agent immediately cuts off its active credentials and any pending sign-in approvals.

## Worker keys and operator responsibility

- Hikari workers use a configurable worker key, defaulting to `insecure-api-key` for local use. Operators exposing worker endpoints across untrusted networks should replace the default key.
- Owner sign-in protects Kadan's user interface and service APIs from unauthorized remote access, but users remain responsible for securing the host computer, operating system accounts, and network transport (such as using HTTPS or a private tunnel when accessing Kadan over the internet).
- Kadan is designed for personal single-owner use rather than multi-user accounts or enterprise isolation.
