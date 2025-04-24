import perspective_viewer from "@finos/perspective-viewer";
// @ts-ignore - Vite specific import syntax for WASM URL
import CLIENT_WASM from "@finos/perspective-viewer/dist/wasm/perspective-viewer.wasm?url";

let initializationPromise: Promise<void> | null = null;

export function initializePerspective(): Promise<void> {
  if (initializationPromise) {
    return initializationPromise;
  }

  initializationPromise = (async () => {
    // Check if the element is already defined before initializing
    if (!window.customElements.get("perspective-viewer")) {
      try {
        console.log("Initializing Perspective client...");
        await perspective_viewer.init_client(fetch(CLIENT_WASM));
        console.log("Perspective client initialized successfully.");
      } catch (error) {
        console.error("Error initializing Perspective client:", error);
        // Reject the promise if initialization fails
        throw error;
      }
    } else {
      console.log("Perspective client already initialized.");
    }
  })();

  return initializationPromise;
}

// Optional: Export the promise directly if needed elsewhere,
// but calling the function is generally safer as it handles the singleton logic.
// export const perspectiveInitialized = initializePerspective();
