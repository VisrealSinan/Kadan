# Image generation

Hikari generates images from a text description for Kadan (including pets and images in chat) and for other apps through its API; Kadan Server has no page for trying it. Requests can choose an aspect, one, two or four images, and an optional seed. A seed is recorded with the result but does not guarantee identical output across models or settings.

Generation uses FLUX.2 Klein 4B downloaded from Kadan Server's AI models. Loading, downloads and available memory can delay or prevent a request. Asking for several images does not promise simultaneous generation.

Progress distinguishes waiting, loading and generation. Percentages and remaining time are estimates. Only completed image results count as success; errors or missing image data must not become substitute artwork.

Hikari returns results to the client and keeps no gallery. Kadan's image-delivery flow stores its artwork through Tsuchi.

Cancelling a request stops waiting and ignores late results. Cleanup can take longer, and an error does not prove that no work happened. Submitting again starts another generation, so clients that save results should check them before retrying uncertain work.

See [Image editing](image-editing.md) for source and reference behavior, and [Image worker architecture](../../architecture/hikari/worker-image.md) for request and cancellation contracts.
