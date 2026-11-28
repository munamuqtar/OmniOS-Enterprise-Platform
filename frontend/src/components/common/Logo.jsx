import { useState } from "react";
import { DEFAULT_NAME, FALLBACK_LOGO, useBranding } from "../../app/providers/branding-context";

function LogoImage({ src, alt, className, height }) {
  const [failed, setFailed] = useState(false);
  return (
    <img src={failed ? FALLBACK_LOGO : src} alt={alt} className={className}
         style={{ height, maxHeight: height, width: "auto", maxWidth: "100%", objectFit: "contain" }}
         onError={() => { if (src !== FALLBACK_LOGO) setFailed(true); }} />
  );
}

/** The company logo uploaded in Organization settings, or the OmniTeckno logo when there is none or it fails to load. */
export default function Logo({ className = "", height = 40 }) {
  const { name, logoUrl } = useBranding();
  const src = logoUrl || FALLBACK_LOGO;
  const alt = name ? `${name} logo` : `${DEFAULT_NAME} logo`;
  return <LogoImage key={src} src={src} alt={alt} className={className} height={height} />;
}
