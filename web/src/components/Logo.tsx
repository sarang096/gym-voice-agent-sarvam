import { Link } from "react-router-dom";
import { BRAND } from "../lib/brand";

export function Logo({ to = "/" }: { to?: string }) {
  return (
    <Link to={to} className="inline-flex items-center gap-2.5">
      <img src="/favicon.svg" alt="" className="size-8" />
      <span className="headline text-2xl tracking-wide">{BRAND}</span>
    </Link>
  );
}
