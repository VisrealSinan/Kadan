# Voice input

Kadan's message box lets you record a spoken message of up to 20 seconds and turn it into editable text:

- Press **Speak your message** and allow microphone access. While waiting for permission, the message box says "Waiting for microphone access…". Voice input requires a secure connection and a browser with microphone support; otherwise Kadan displays "Microphone isn't available here."
- While recording, the box shows "Listening for up to 20 seconds…". Choose **Stop and turn speech into text** to release the microphone and transcribe the recording (showing "Turning speech into text…").
- **Hikari** transcribes your audio using its built-in Qwen3-ASR 1.7B model, so the **Dictation** AI model must be downloaded in [Settings › AI models](../settings/ai-models.md).
- Transcribed text is added to your current draft for review—it is never sent automatically. Sending it behaves identically to a typed message (same chat, personality, history, tools, and retry behavior). Raw audio is not stored as an attachment.
- If recording or transcription fails, your existing draft stays untouched and Kadan explains what went wrong: "Couldn't turn speech into text. Try again.", "Didn't catch that. Try again.", "Recording stopped. Try again.", "The microphone disconnected. Try again.", or "Can't start the microphone."
- Choosing **Discard recording** or leaving the message box releases the microphone immediately and ignores any late result.

Voice input is for single dictated drafts; it does not provide continuous listening, spoken replies, barge-in, or full voice calls.
