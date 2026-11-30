# Security and remote access

Kadan protects remote access with a single owner password while keeping local use on the computer running Kadan automatic.

## Owner sign-in for remote access

Kadan, Tsuchi, and the Combined API work together to manage owner sign-in and remote sessions:

- **Local use stays seamless:** Opening Kadan on the computer that hosts it does not ask for a password.
- **Remote access is blocked until set up:** Before an owner password is created, requests from another device, browser, or network address are rejected and instructed to set up an owner password on the host computer first.
- **Set up and manage in Settings:** On the host computer, the owner creates, changes, or removes the owner password under **Settings → Remote access** (available in both Kadan and Kadan Server). Passwords must be at least 8 characters long and cannot be only spaces.
- **Changing or removing the password:** Changing the password from a remote device requires entering the current password. On the host computer, the owner can reset or remove the password directly. Changing the password signs out other remote devices by default; removing the password signs out every remote device and blocks remote access until a new password is created.
- **Signed-in devices and session revocation:** Signed-in remote devices stay signed in across reloads and appear under **Settings → Remote access → Signed-in devices**, where the owner can sign out a single device or sign out all remote devices at once. Signing out or revoking a session takes effect immediately.
- **Connected computers and Work:** When you sign in from Kadan Desktop in **Another computer** mode over your local network or private Tailscale, Kadan saves a Work sign-in for that computer so it can reconnect after you quit and reopen the app. Use **Settings → Computers → Revoke** to invalidate that sign-in immediately and take the computer offline for Work. Removing the owner password or changing it with **Sign out all other devices** selected (the default) also invalidates these sign-ins and takes the connected computers offline. Sign in again on a computer to make it available for Work.
- **Sign-in protection:** Repeated incorrect password attempts are temporarily slowed down and report a clear message asking the user to wait before trying again.
- **Connecting external apps:** Approving an external app connection on the Group Chat approval screen requires an owner sign-in when accessed remotely. The screen shows where the app will return before you approve. Connected agents use their own sign-ins for Group Chat, their private chat with you, and the Work actions available through that connection.
- **Public internet isolation for Group Chat connections:** A public Tailscale Funnel link exposes only the Group Chat connection and the steps needed to find and approve it. External agents use Work exclusively through an authenticated Group Chat connection. The Work workspace and the rest of Kadan's web interface, storage, and inference remain unreachable at the public address, even with an owner browser sign-in. You can still use Kadan locally or sign in over your private network.
- **Public connection abuse protection & immediate revocation:** Repeated failed connection attempts, invalid sign-in requests, or oversized payloads against public Group Chat endpoints are rejected or temporarily slowed down with plain-language messages. Pausing, replacing the connection key for, or revoking an external agent immediately cuts off its active credentials and any pending sign-in approvals.

## Guided Tailscale and public link setup

Kadan and Tsuchi provide guided setup under **Settings → Remote access** in both Kadan and Kadan Server. From there you can reach Kadan from your other devices or connect external apps.

- **Owner password required first:** Turning on private Tailscale access or a public link for external apps requires an owner password to be set first so an unprotected computer cannot be shared accidentally.
- **Step-by-step automatic detection:** Kadan automatically detects whether Tailscale is installed on the host computer (on both Windows and Linux), whether the Tailscale app is running, whether the computer is signed in, and whether private access or a public link is already turned on.
- **Guided install and browser sign-in:** If Tailscale is missing, Kadan provides a direct download link for the computer's operating system and a **Check again** button. If Tailscale needs sign-in, Kadan provides a one-click sign-in button that opens Tailscale's browser login page and automatically updates once sign-in finishes.
- **Two clear sharing modes:** Once signed in, the owner on the host computer can turn on **Private access (your devices)** (reachable only by devices signed into their Tailscale account with their Kadan owner password), turn on **Public link for external apps** (adds public internet reachability strictly for Group Chat while keeping full Kadan private to their Tailnet and owner password), or turn Tailscale sharing off at any time.
- **Connecting ChatGPT:** When Tailscale sharing is active, Kadan detects the live address and shows a copyable link in **Settings → Remote access**. Once you set an owner password and turn on **Public link for external apps**, [Group Chat](kadan/group-chat.md#adding-and-managing-external-agents) shows the address and guides you through connecting ChatGPT.
- **Waiting, failure, and recovery:** If Tailscale is stopped, needs machine approval, or requires turning on HTTPS or public Funnel in the user's Tailscale account, Kadan shows a plain-language message with a direct link to the Tailscale setting and a retry or **Check again** action. If another local app already owns Tailscale's main HTTPS address, Kadan warns before replacing it. From a remote browser or a desktop app in Connect mode, Tailscale status and the active address remain readable, while changing host Tailscale settings is restricted to the computer hosting Kadan.

## Worker keys and operator responsibility

- Hikari workers use a configurable worker key, defaulting to `insecure-api-key` for local use. Operators exposing worker endpoints across untrusted networks should replace the default key.
- Owner sign-in protects Kadan's user interface and service APIs from unauthorized remote access, but users remain responsible for securing the host computer, operating system accounts, and network transport (such as using HTTPS or a private tunnel when accessing Kadan over the internet).
- Kadan is designed for personal single-owner use rather than multi-user accounts or enterprise isolation.
