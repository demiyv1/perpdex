import { redirect } from "next/navigation";

export const metadata = { title: "OLP Monitor · Test" };

export default function OlpPage() {
  redirect("/dex/variational/olp");
}
