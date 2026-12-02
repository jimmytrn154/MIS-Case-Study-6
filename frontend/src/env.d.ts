/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "1" in the offline replay build (npm run build:replay) */
  readonly VITE_REPLAY?: string;
}

declare module "virtual:replay-private" {
  const assets: { images: Record<string, string>; tryon: unknown[] };
  export default assets;
}
