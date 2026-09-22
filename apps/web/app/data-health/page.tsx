import { redirect } from "next/navigation";

export const metadata = { title: "Data Health" };

export default function DataHealthPage() {
  redirect("/dex/variational/data-health");
}
