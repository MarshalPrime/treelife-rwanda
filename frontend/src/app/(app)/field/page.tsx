"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function LegacyFieldRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/maintenance");
  }, [router]);
  return <p className="loading">Redirecting to Maintenance…</p>;
}
