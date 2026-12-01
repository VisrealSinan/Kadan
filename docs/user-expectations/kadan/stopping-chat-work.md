# Stopping chat work

Sending a chat message saves it and queues the agent's reply. Closing the browser or navigating away must not cancel that work; reopening the chat shows its saved messages and work state.

The chat's **Stop** button, beside Send while the agent is working, cancels the queued and running reply work for that chat. It shows "Stopping…" while it works, and the status line says "Reply stopped." afterwards. Messages already delivered remain in the chat; stopping is not an undo operation.

Chat Stop does not stop work the agent already handed to [T3 Code](plugins.md). Ask the agent to interrupt that work or stop it directly in T3 Code.

Once cancellation is recorded, the cancelled run must not deliver another message or execute a saved command. Inference may take until the runner's next ownership check to stop, so the interface must not imply that GPU work ends instantly.

Picture making has its own **Stop picture** button on the status line. Stopping a chat reply does not cancel a picture already requested. That picture may finish later and wake the agent to deliver it in the same chat. To stop both, the user must stop the reply and the picture separately.

The status line says "Stopping your picture…" while cleanup is pending, then "Picture stopped." when complete. A failure says "Couldn't make your picture." and must remain distinguishable from a successful stop.

A service restart must recover durable work without duplicating messages already delivered. It must not restart a cancelled reply. The user can send another message in the same chat after stopping.

See the [chat behavior and persistence design](../../architecture/kadan/agent-conversations.md) for the supporting service contract.
