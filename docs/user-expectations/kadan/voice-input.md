# Voice input

Kadan's message box can record one spoken message of up to 20 seconds. Recording starts only after the user presses **Speak your message** and allows microphone access; while waiting, the box says "Waiting for microphone access…". The microphone needs a secure connection and a browser that can record. Where it can't be used, Kadan says "Microphone isn't available here."

While recording, the box says "Listening for up to 20 seconds…". **Stop and turn speech into text** releases the microphone, and Hikari turns the audio into text with its fixed Qwen3-ASR 1.7B AI model while the box says "Turning speech into text…". The **Dictation** AI model must be downloaded in [Settings › AI models](../settings/ai-models.md). A failure leaves the existing draft intact and says what happened: "Couldn't turn speech into text. Try again.", "Didn't catch that. Try again.", "Recording stopped. Try again.", "The microphone disconnected. Try again." or "Can't start the microphone."

The text is added to the current draft for review and editing. It is not sent automatically. Pressing Send uses the same agent chat, personality, history, tools and retry behavior as a typed message. Raw audio is not saved as a chat attachment.

**Discard recording** or leaving the message box releases the microphone and ignores any late text. Voice input does not implement continuous listening, spoken replies, barge-in, or a complete voice call.
