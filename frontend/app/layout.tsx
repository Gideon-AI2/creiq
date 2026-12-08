import "./globals.css";

import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "CREIQ",
  description: "Location intelligence for commercial real estate",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="topbar">
          <Link href="/" className="brand">CREIQ</Link>
          <span className="muted">Baltimore City</span>
          <nav>
            <Link href="/">Map</Link>
            <Link href="/data">Data sources</Link>
          </nav>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
