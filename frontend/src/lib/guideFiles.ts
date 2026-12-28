// The guide's chapters (#372), bundled at build time: Vite reads every `docs/guide/<lang>/*.md`
// as text, so the Help page works offline and needs no request. The Dockerfile's page stage
// copies `docs/guide/` next to `frontend/` for this import.
import { buildGuide, type Guide } from "./guide";

const files = import.meta.glob<string>("../../../docs/guide/*/*.md", { query: "?raw", import: "default", eager: true });

export const GUIDE: Guide = buildGuide(files);
