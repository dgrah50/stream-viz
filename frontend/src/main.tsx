import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./theme.css";
import App from "./App.tsx";
import { initializePerspective } from "./perspective-init";

// Initialize Perspective asynchronously.
// We don't need to await it here; components can handle waiting if necessary,
// or we assume it completes before relevant components mount.
initializePerspective().catch((err) => {
  console.error("Perspective initialization failed:", err);
  // Handle initialization failure, e.g., show an error message to the user
});

createRoot(document.getElementById("root")!).render(
  // <StrictMode>
  <App />
  // </StrictMode>
);
