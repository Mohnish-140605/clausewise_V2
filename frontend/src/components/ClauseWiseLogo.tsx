interface ClauseWiseLogoProps {
  size?: number;
  compact?: boolean;
}

export default function ClauseWiseLogo({ size = 32, compact = false }: ClauseWiseLogoProps) {
  return (
    <span className="cw-brand">
      <span
        className="cw-brand-mark"
        style={{ width: size, height: size }}
        aria-hidden="true"
      >
        <svg width={Math.round(size * 0.62)} height={Math.round(size * 0.62)} viewBox="0 0 24 24" fill="none">
          <path
            d="M6 4h9l3 3v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"
            stroke="currentColor"
            strokeWidth="1.75"
          />
          <path
            d="M9 11h6M9 15h4"
            stroke="#818CF8"
            strokeWidth="1.75"
            strokeLinecap="round"
          />
        </svg>
      </span>
      {!compact && <span className="cw-brand-wordmark">ClauseWise</span>}
    </span>
  );
}
