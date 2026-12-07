/**
 * Plain names for the detector's pages and files, for shop clicks that arrive
 * without a label of their own.
 */
const PAGE_NAMES: Record<string, string> = {
  "/dashboard": "Sale page",
  "/search": "Search",
  "/notifications": "Inbox",
  "/documents": "Shoes",
  "/documents/finance": "Running shoes",
  "/documents/hr": "Court shoes",
  "/documents/engineering": "Street shoes",
  "/reports": "My orders",
  "/reports/monthly": "Bag",
  "/reports/annual": "Wishlist",
  "/profile": "Account",
  "/settings": "Settings",
  "/admin": "Staff area",
  "/admin/exports": "Customer data export",
};

export function clickText(type: string, target: string | null) {
  if (type === "LOGIN_FAILED") return "Typed a wrong password";
  if (type === "LOGIN_SUCCESS") return "Signed in";
  if (type === "LOGOUT") return "Signed out";
  if (type === "DOWNLOAD") return `Downloaded: ${target}`;
  return `Opened: ${PAGE_NAMES[target ?? ""] ?? target}`;
}
