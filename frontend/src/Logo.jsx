export default function Logo({ size = 34 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-label="DevPilot">
      <defs>
        <linearGradient id="dp-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7cc4ff" />
          <stop offset="1" stopColor="#a78bfa" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill="url(#dp-g)" />
      <path d="M8 16.5 24 8l-5 16-3.5-6.5z" fill="#0a0e14" />
      <path d="M15.5 17.5 24 8" stroke="#7cc4ff" strokeWidth="1.2" fill="none" />
    </svg>
  );
}