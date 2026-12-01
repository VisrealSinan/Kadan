# AI models

**Settings › AI models** shows what is ready to use and what still needs a download. Kadan uses one fixed AI model for each ability. Users never choose between competing AI models.

## Readiness

One status line at the top says **Everything is ready**, **Downloading…** or **More downloads needed**, with how many abilities are ready and how much disk space all AI models need. It checks again every few seconds while a download runs, and less often otherwise. If Kadan can't be reached, the section shows the problem with **Try again** instead of stale readiness.

Each ability is listed by what it does (Chat & thinking, Images, Dictation, Reading aloud) with a one-line description, and the AI model's own name and download size underneath. Its status is one of: Ready, Waiting to download, a download percentage with a progress bar, or **Can't check**. An ability that needs a download shows **Download**; one whose download stopped shows **Try again** and "The download didn't finish." with the reason under **Details**.

**Can't check** means the part of Kadan that checks AI models isn't running. The row says "Restart Kadan to see if this ability is ready." with **Open Advanced**, where **Restart** lives.

## Downloading

- **Download everything** downloads every missing AI model; while downloads run it shows the overall percentage.
- Before anything starts, a dialog shows how many AI models will download, the disk space they use and each license notice. **Accept and download** turns on only after ticking "I've read and accept each license shown."
- Downloads keep going while you use Kadan or close Settings. Progress is an estimate until the download finishes. When a download finishes, the AI model is saved on the computer. Kadan still needs to load it, and each request needs enough free memory.
- If a request to start downloads fails or times out, the section says "Some downloads may have started." and offers **Try again**, which checks again before you retry.

## More options

Collapsed by default, **More options** changes the chat AI model:

- **Chat AI model size**: **Smaller** replies faster and needs less memory and disk space; **Higher quality** gives slightly better replies and needs more.
- **Content filter**: **Standard** may turn down some requests; **Unfiltered** replies more freely, and you are responsible for how it is used.

You may need another download after changing these. Earlier downloads stay on disk. See [Model settings and downloads](../hikari/model-settings.md) for storage and verification details.
