import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App";
import { loadReplay } from "./api/mockClient";
import { REPLAY } from "./api/replay";

// Replay build: load the recorded fixtures and private assets before the first render (CLAUDE.md §13).
(REPLAY ? loadReplay() : Promise.resolve()).then(() =>
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  ),
);
