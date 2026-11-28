import { useEffect } from "react";
import { HashRouter, Route, Routes } from "react-router-dom";
import { api } from "./api/client";
import { DisclaimerBanner, Header, ScenarioBar } from "./components/Chrome";
import { Inspector } from "./overlays/Inspector";
import { CartPage, CatalogPage, PostPurchasePage, ProductPage } from "./pages/Pages";
import { useStore } from "./store/useStore";

// Hash routing so the M7 single-file replay build works offline.
export default function App() {
  const { mode, setManifest, setObserved } = useStore();
  useEffect(() => {
    api.manifest().then((m) => setManifest(m.images)).catch(() => setManifest([]));
    api.observedFailures().then(setObserved).catch(() => undefined);
  }, [setManifest, setObserved]);

  return (
    <HashRouter>
      <div className={`min-h-screen ${mode === "failing" ? "bg-stone-50 font-serif" : "bg-slate-50"} text-slate-900`}>
        <DisclaimerBanner />
        <Header />
        <ScenarioBar />
        <main className="mx-auto max-w-6xl px-4 py-6">
          <Routes>
            <Route path="/" element={<CatalogPage />} />
            <Route path="/product/:sku" element={<ProductPage />} />
            <Route path="/cart" element={<CartPage />} />
            <Route path="/order" element={<PostPurchasePage />} />
            <Route path="*" element={<p className="text-sm">Page not found.</p>} />
          </Routes>
        </main>
        <Inspector />
      </div>
    </HashRouter>
  );
}
