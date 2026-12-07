import { useEffect } from "react";

/** The Solewise shop is its own static website in public/solewise. */
export function OpenShop() {
  useEffect(() => {
    window.location.replace("/solewise/index.html");
  }, []);
  return <p>Opening the shop…</p>;
}
