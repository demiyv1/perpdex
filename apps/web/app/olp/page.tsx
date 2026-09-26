import { redirect } from "next/navigation";

export const metadata = { title: "On-chain Verification Data" };

export default function OlpPage() {
  redirect("/dex/variational/olp");
}
