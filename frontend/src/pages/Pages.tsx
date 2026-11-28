import { useParams } from "react-router-dom";
import { Loading } from "../components/Bits";
import { useProduct } from "../lib/hooks";
import { FailingCart, FailingCatalog, FailingPostPurchase, FailingProduct } from "../modes/failing/Failing";
import { TurnaroundCart } from "../modes/turnaround/Cart";
import { TurnaroundCatalog } from "../modes/turnaround/Catalog";
import { TurnaroundPostPurchase } from "../modes/turnaround/PostPurchase";
import { TurnaroundProduct } from "../modes/turnaround/Product";
import { useStore } from "../store/useStore";

const useFailing = () => useStore((s) => s.mode) === "failing";

export const CatalogPage = () => (useFailing() ? <FailingCatalog /> : <TurnaroundCatalog />);
export const CartPage = () => (useFailing() ? <FailingCart /> : <TurnaroundCart />);
export const PostPurchasePage = () => (useFailing() ? <FailingPostPurchase /> : <TurnaroundPostPurchase />);

export function ProductPage() {
  const { sku = "" } = useParams();
  const failing = useFailing();
  const { data, error } = useProduct(sku);
  // Render only a payload that matches the current mode (avoids flashing the other mode's view).
  if (!data || (failing ? !data.failing : !data.offer)) return <Loading error={error} />;
  // key by SKU so per-product UI state (e.g. "Show More") never carries over between products
  return failing ? <FailingProduct key={data.sku_id} p={data} /> : <TurnaroundProduct key={data.sku_id} p={data} />;
}
