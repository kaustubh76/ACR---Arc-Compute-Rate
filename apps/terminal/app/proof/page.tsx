import type { Metadata } from "next";
import { ProofView } from "./view";

export const metadata: Metadata = {
  title: "Every print, stored where you can check it · ACR Proof of Print",
  description:
    "Every hourly ACR print and every agent payment made against one is stored on Walrus, with its hash recorded on Arc. Your browser checks one against the other.",
  // Crawlable but not indexable, like the float surfaces: everything here is a
  // read of a public chain and a public store, and none of it is a search result.
  robots: { index: false, follow: true },
};

export const dynamic = "force-dynamic";

/* No server payload, deliberately: the point of this page is that the reader's
   own browser reads Arc and Walrus, so a server-rendered number would be our
   word for it. The client hook owns every value, as on /float. */
export default function ProofPage() {
  return <ProofView />;
}
