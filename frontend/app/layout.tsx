import type { Metadata } from "next";
import "./globals.css";
import "@xyflow/react/dist/style.css";
export const metadata: Metadata = { title: "ReverseLens", description: "Local-first Android reverse-engineering workbench" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
