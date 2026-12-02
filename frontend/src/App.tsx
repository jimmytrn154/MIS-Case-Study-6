import { useEffect } from "react";
import { HashRouter, Route, Routes } from "react-router-dom";
import { api } from "./api/client";
import { AssistantPanel, KillSwitchBanner, useStatusPolling } from "./components/Assistant";
import { DisclaimerBanner, Header, ReplayBadge, ScenarioBar } from "./components/Chrome";
import { AuditPage } from "./pages/AuditPage";
import { RedTeamPage } from "./pages/RedTeamPage";
import { Annotate } from "./overlays/Annotate";
import { Inspector } from "./overlays/Inspector";
import { TryOnModal } from "./components/TryOn";
import { CartPage, CatalogPage, PostPurchasePage, ProductPage } from "./pages/Pages";
import { useStore } from "./store/useStore";

// Hash routing so the M7 single-file replay build works offline.
export default function App() {
  const { mode, setManifest, setObserved } = useStore();
  useStatusPolling();
  useEffect(() => {
    api.manifest().then((m) => setManifest(m.images)).catch(() => setManifest([]));
    api.observedFailures().then(setObserved).catch(() => undefined);
  }, [setManifest, setObserved]);

  return (
    <HashRouter>
      <div className={`min-h-screen ${mode === "failing" ? "bg-stone-50 font-serif" : "bg-slate-50"} text-slate-900`}>
        <ReplayBadge />
        <DisclaimerBanner />
        <KillSwitchBanner />
        <Header />
        <ScenarioBar />
        <main className="mx-auto max-w-6xl px-4 py-6">
          <Routes>
            <Route path="/" element={<CatalogPage />} />
            <Route path="/product/:sku" element={<ProductPage />} />
            <Route path="/cart" element={<CartPage />} />
            <Route path="/order" element={<PostPurchasePage />} />
            <Route path="/audit" element={<AuditPage />} />
            <Route path="/redteam" element={<RedTeamPage />} />
            <Route path="*" element={<p className="text-sm">Page not found.</p>} />
          </Routes>
        </main>
        <AssistantPanel />
        <TryOnModal />
        <Inspector />
        <Annotate />
      </div>
    </HashRouter>
  );
}
